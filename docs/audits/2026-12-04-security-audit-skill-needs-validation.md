# NEEDS VALIDATION – compendius-textgenerator-sc26 @ 25b42f2 (v3.0.1)

Quick-Profil, nur Quellen. Diese Einträge sind priorisierte Hinweise ohne Schweregrad, keine bestätigten Schwachstellen. Jede offene Frage ist eine Tatsache aus Laufzeit oder Hosting, die im Quelltext nicht sichtbar ist.

## NV-1: A caller's own b-api key can switch the service-wide LLM route to the direct provider for every caller

Fingerprint: `app/llm/client.py:BApiClient._attempts:route-fallback-shared-from-request-key`

When B_API_ROUTE is set and B_API_PROVIDER names a real provider (the shipped .env.example sets B_API_ROUTE=kompendium, B_API_PROVIDER=openai and B_API_KEY_SOURCE=auto), a request can carry its own b-api credential: a bdt_ bearer token in auto or delegation mode, or any bearer or X-API-Key in request mode. If the b-api router answers that credential with 400 'No route configured' or with 404, BApiClient._attempts raises RouteMissingError before it reaches the request-key branch. chat() then calls self._route_missing(), which sets RouteFallback._missing_until to now + 600 s on the one client that serves every request in the worker. For the next ten minutes, every chat() call from every request skips the operator's route, including calls billed to the service's own B_API_KEY. Those calls go straight to /api/v1/llm/<B_API_PROVIDER>/chat/completions with B_API_MODEL, so the route's reserve models and its pricing and deployment policy no longer apply. /health also reports route_missing during that time. A caller who can repeat the request can renew the switch every ten minutes. The code's own no_route docstring says that an answer to a request's key speaks of that key's routes, not the service's (D106). The sibling handling for 401/402/403/404 and route_stop is confined to the request (_refuse on the RequestKey, _own_key_until), but the RouteMissingError raise on line 562 runs before that branch. Source supports only a routing-policy change. It does not show a credential disclosure: during the fallback each call still carries its own request's key or the service's key (_key_header).

**Grundursache (beansprucht):** BApiClient._attempts (app/llm/client.py:559-562) raises RouteMissingError when `routed and self.route_fallback.provider and (missing_route or status == 404)`, before it reads request_key() at line 564. chat() (line 344-345) handles that error by calling self._route_missing(), and RouteFallback.note_missing() (app/llm/routing.py:100) writes one per-client timestamp. That timestamp is shared by all requests and by both key scopes, the caller's key and the service's B_API_KEY.

**Spur:**

1. `app/api/b_api_key.py:17` (entrypoint, take_b_api_key): App-wide async dependency reads the caller's headers through offered_key and stores the result as the request's RequestKey via use_request_key (line 32).
2. `app/llm/credentials.py:98` (propagation, offered_key): In auto mode a bearer whose last token starts with bdt_ becomes the request key. _check (line 109) only requires sendable characters and a minimum length; the token is not validated against the b-api.
3. `app/llm/client.py:336` (propagation, BApiClient.chat): While the fallback is inactive the call is routed: it posts to /api/v1/llm/router/ with the route name and the caller's key (_key_header, line 833).
4. `app/llm/client.py:561` (propagation, BApiClient._attempts): On 400 'No route configured' or on 404 it raises RouteMissingError (line 562) without checking request_key(). The request-key branch starts only at lines 564-566.
5. `app/llm/client.py:344` (propagation, BApiClient.chat): except RouteMissingError: self._route_missing() (line 345), with no request_key() check, then a retry to the direct provider.
6. `app/llm/routing.py:100` (sink, RouteFallback.note_missing): Sets the shared _missing_until to now + ROUTE_RECHECK_S (600 s). For every later chat() call, active() is then true, so routed is false (client.py:336) and _chat_url (line 365) targets the direct provider.

**Belege:**

- `app/llm/routing.py:37`: no_route docstring: with a request's key the answer speaks of that key's routes, not the service's (D106).
- `app/llm/client.py:566`: The request-key branch confines other refusals to the request, but it runs only after the raise at line 562.
- `app/llm/client.py:253`: One RouteFallback per BApiClient. app/wiring.py:224 builds one client that serves all requests of the worker.
- `app/llm/client.py:238`: _own_key_until separates stops on the service's own key from request keys. The route fallback has no such split.
- `app/compendium/gateway.py:125`: /health status reads the shared route_fallback.active() and reports the direct provider and route_missing for the whole service.
- `.env.example:61`: The shipped example sets B_API_ROUTE=kompendium, together with B_API_PROVIDER=openai (line 59) and B_API_KEY_SOURCE=auto (line 56).
- `tests/test_route_fallback.py:124`: test_a_missing_route_met_with_the_token_of_a_request_keeps_its_llm checks only the token's own request. No test asserts that a later call without a key still uses the router.

**Offene Fragen (Blocker):**

- The owner declined local sandboxed execution for this run, so no local observation of the shared fallback state is possible.
- Not source-visible: whether the b-api router answers 400 'No route configured' or 404, rather than 401, to a caller credential (a valid delegation token of another key, or an invalid bdt_ token) that lacks the route while the service's key or a global route has it. If the b-api always answers 401 to such credentials, the branch is unreachable for a caller.

**Nächster lokaler Schritt (begrenzt, offline):** Offline, in the style of tests/test_route_fallback.py, with the existing BApi mock transport and Clock. Build the client with key 'service-key', route 'kompendium' and provider 'openai'. Make the mock router answer 400 'No route configured for model kompendium' only when the authorization header carries the caller token, and 200 for X-API-Key 'service-key'. Call use_request_key(RequestKey('Authorization', 'Bearer bdt_' + 't'*40)) and then llm.chat(MESSAGES, max_output_tokens=10). Then call use_request_key(None) and llm.chat(MESSAGES, max_output_tokens=10) again. Expected if vulnerable: llm.route_fallback.active() is True and the second call's path is /api/v1/llm/openai/chat/completions instead of /api/v1/llm/router/chat/completions. Repeat with status 404 for the caller token.

**Prüfung durch den Betreiber (ohne Prüfverkehr):** Owner-observed on staging only, no audit traffic: send one request with a delegation token of a test b-api key that has no route 'kompendium'. Record whether the b-api answers 400 'No route configured', 404 or 401. Also record whether /health then reports route_missing=true and provider=openai for about ten minutes, while requests without a token would otherwise use the route.


## NV-2: One anonymous POST /api/v2/compendium can tie up a worker: defuse() scans a kept existing_markdown block in quadratic time

Fingerprint: `app/markup/safe_markdown.py:_DEFUSE:_OWN-lazy-comment-scan-on-kept-blocks`

By default, POST /api/v2/compendium needs no API key and has no rate limit (API_KEYS is empty and RATE_LIMIT is 0). The route accepts existing_markdown of up to 2,000,000 characters in a body of up to 13,000,000 bytes. parse_document keeps the text of every block whose marker reads status=redaktionell-geprüft. It also keeps every unnamed block when regenerate_sections is set. The text is kept raw: it is not escaped, and the marker's hash= value is matched as [0-9a-f]+ but never checked. Writer.write copies the kept text unchanged into a Section through _preserved_section (writer.py:122/250). It then runs defuse() on every section, kept ones included (writer.py:203-204). In _DEFUSE, the first alternative is _OWN. Its branches '<!-- f: [^\n]*? -->' and '<!-- kompendium:section [^\n]*? -->' expand a lazy [^\n]*? up to the end of the line every time they meet an opener with no ' -->'. The match then fails, the html alternative matches only the '!', and sub() moves on to the next opener. A kept block made of the line '<!-- f: ' repeated k times on one line therefore costs about n^2/16 character steps for n = 8k: about 2.5e9 at n = 200,000 and about 2.5e11 at n = 2,000,000. SECTION_RE and MARKER_LINE_RE do not stop this. MARKER_LINE_RE flags only lines that start with '<!-- kompendium:section'. The template only needs a real content slot id, which the open GET templates route lists. CPython's re module does not release the GIL, and the request Deadline is only checked between steps. So one such request would hold one worker process's CPU for a long time and slow that process's other requests. Execution was declined, so the growth curve and the stall were not measured.

**Grundursache (beansprucht):** _OWN in app/markup/safe_markdown.py:43 places an unbounded lazy [^\n]*? between '<!-- f: ' (or '<!-- kompendium:section ') and ' -->'. _DEFUSE.sub retries it at every opener, so a line with many unclosed openers is scanned once per opener: quadratic. Kept blocks of existing_markdown reach defuse() unescaped and with no limit on line length (regeneration.py:150, writer.py:122/204).

**Spur:**

1. `app/api/v2/routes.py:55` (entrypoint, generate_compendium): POST /api/v2/compendium; the rate_limited and require_api_key dependencies are off with the defaults RATE_LIMIT=0 and API_KEYS='' (settings.py:373, 386)
2. `app/api/body_limit.py:24` (propagation, LARGE_BODY_BYTES): The compendium route accepts 6 * 2,000,000 + 1,000,000 = 13,000,000 bytes, sized for existing_markdown
3. `app/domain/requests.py:527` (propagation, GenerateRequest.existing_markdown): max_length is EXISTING_MARKDOWN_MAX_CHARS (2,000,000); the field is listed in VERBATIM_FIELDS (line 426), so it is not normalized
4. `app/compendium/world.py:261` (propagation, _preserved): to_keep(parse_document(existing_markdown)) keeps reviewed blocks, or every unnamed block when regenerate_sections is set; the only check is that the slot id exists in the template
5. `app/compose/regeneration.py:150` (propagation, parse_document): The block text from SECTION_RE becomes PreservedSection.text unescaped, with no line-length limit; the hash group is never checked
6. `app/synthesis/writer.py:122` (propagation, Writer.write): _preserved_section copies block.text unchanged into the Section (writer.py:250)
7. `app/synthesis/writer.py:204` (propagation, Writer.write): section.text = defuse(section.text) runs for every section, kept ones included
8. `app/markup/safe_markdown.py:95` (sink, defuse): _DEFUSE.sub over the kept text; the _OWN branch scans lazily to the end of the line at every unclosed '<!-- f: ' opener: quadratic CPU time while holding the GIL

**Belege:**

- `app/markup/safe_markdown.py:43`: _OWN has '<!-- (?:kompendium:section [^\n]*?|f: [^\n]*?|/f) -->' with no upper bound on the lazy scan
- `app/markup/safe_markdown.py:44`: _DEFUSE tries the kept (_OWN) alternative first at every position; the next fallback, (?<=<)!, matches only the '!', so the scan restarts at the next opener
- `app/synthesis/writer.py:199`: Comment saying kept blocks are deliberately included in the defuse net
- `app/synthesis/writer.py:250`: _preserved_section sets text=block.text unchanged
- `app/domain/requests.py:25`: EXISTING_MARKDOWN_MAX_CHARS = 2_000_000
- `app/settings.py:386`: api_keys defaults to empty, so the endpoints answer everyone; rate_limit defaults to 0 (line 373)
- `app/compose/regeneration.py:35`: SECTION_RE requires hash=[0-9a-f]+, but no code reads or checks the hash group; the text group (.*?) has no length or line limit
- `app/compose/regeneration.py:40`: MARKER_LINE_RE flags only lines that start with '<!-- kompendium:section', so a line of '<!-- f: ' openers passes
- `app/markup/formulas.py:25`: Comparable control: MAX_FORMULA_CHARS = 500 bounds _FORMULA's lazy scan so it stays linear; _OWN has no such bound

**Offene Fragen (Blocker):**

- The owner declined local sandboxed execution for this run, so the quadratic growth of defuse() and the resulting worker stall could not be observed locally
- Whether one request reaches Writer.write in a deployment, and whether its CPU stall affects other callers, depends on deployed facts: API_KEYS and RATE_LIMIT values, a gateway or ingress body-size cap below 13 MB, gateway request timeouts, the number of uvicorn workers or replicas, and liveness-probe timeouts

**Nächster lokaler Schritt (begrenzt, offline):** In an approved offline sandbox with CPU and wall-clock limits (for example 60 s), import app.markup.safe_markdown and time defuse('<!-- f: ' * k) for k = 1000, 2000, 4000, 8000. Expect about 4x per doubling. Linear control: defuse('<\\!-- f: ' * k) and defuse('<!-- f: x -->' * k). Optional end-to-end check: a FastAPI TestClient POST to /api/v2/compendium, llm-free, with a default-template content slot id, a fixture ZIM, and existing_markdown of the form '### T\n<!-- kompendium:section id=<slot> status=redaktionell-geprüft hash=0 -->\n\n' + '<!-- f: ' * 4000. Measure handler time against the same request with the openers escaped. Regression test for the fix: bound the scan (for example [^\n]{0,200}? before ' -->'), or find ' -->' once per line, and assert that 50,000 openers finish in linear time.

**Prüfung durch den Betreiber (ohne Prüfverkehr):** Without sending any audit traffic, the owner checks in the deployed configuration: whether API_KEYS is set and RATE_LIMIT is above 0; any body-size cap at the ingress, gateway or Hostinger proxy below 13,000,000 bytes; the gateway request timeout; the number of uvicorn workers and replicas; and the liveness/readiness probe timeouts and failure threshold of the API container.


## NV-3: Any pushed v* tag publishes the tagged commit as a release image and chart without checking it is reviewed or on main

Fingerprint: `ci-github-tag-publish-without-main-ancestry`

In .github/workflows/ci.yml, a push of any tag matching v* starts the workflow (line 11). The publish job then runs with packages: write (lines 96, 101) and pushes ghcr.io/<repo> as {{version}}, {{major}}.{{minor}} and the short SHA (lines 160-162, push: true at 168). The chart job runs with packages: write (lines 193, 198) and helm-pushes the OCI chart (line 223). The only release gate is in the chart job: it compares the tag name with Chart.yaml from the same tagged commit (lines 210-214), so the author of that commit controls both sides. Neither job checks that the tagged commit is reachable from main. The 'Still the newest commit of main' step (lines 137-146) checks main only to decide whether to publish :latest and :main, and does not gate the versioned tags. As a result, the floating X.Y tag, a new X.Y.Z tag and the chart can come from a commit that was never reviewed. Who can do this depends on host settings: tag rulesets, main branch protection and who holds write access. The evaluated workflow is the one in the tagged commit itself, so an ancestry check added to ci.yml can be deleted in that same commit. A source-only fix would just move trust. The invariant needs a host-side control: a tag ruleset restricting who can create v* tags, or a GitHub environment with deployment protection or required reviewers that the publish and chart jobs must use.

**Grundursache (beansprucht):** Release publication to GHCR (image version tags and OCI chart) is authorized by the tag ref name alone. The workflow never binds the tagged commit to reviewed main history, so the safety of the release depends on repository-host tag protection that the source cannot show.

**Spur:**

1. `.github/workflows/ci.yml:11` (entrypoint, on.push.tags): Any pushed tag matching v* triggers the workflow, using the workflow file of the tagged commit
2. `.github/workflows/ci.yml:96` (propagation, jobs.publish.if): publish runs for any refs/tags/v* ref (non-PR) with packages: write; no ancestry or environment gate
3. `.github/workflows/ci.yml:161` (propagation, jobs.publish.steps.meta): semver {{major}}.{{minor}} tag derived from the tag name moves the floating X.Y image tag; {{version}} and the SHA tag are also produced
4. `.github/workflows/ci.yml:212` (propagation, jobs.chart.steps.Package): Only release gate compares the tag with Chart.yaml version from the same tagged commit, which the tagger controls
5. `.github/workflows/ci.yml:223` (sink, jobs.chart.steps.Push): helm push of the packaged chart to oci://ghcr.io/<owner>/charts using GITHUB_TOKEN with packages: write

**Belege:**

- `.github/workflows/ci.yml:101`: publish job grants packages: write
- `.github/workflows/ci.yml:168`: build-push-action push: true pushes the metadata-action tags to GHCR
- `.github/workflows/ci.yml:144`: main-tip comparison only toggles :latest/:main; versioned tags are pushed regardless
- `.github/workflows/ci.yml:193`: chart job gated only on push event and refs/tags/v prefix
- `.github/workflows/ci.yml:198`: chart job grants packages: write

**Offene Fragen (Blocker):**

- Whether GitHub tag rulesets or protected tags restrict who may create or move v* tags is a repository-host setting that the source does not show
- Whether main requires reviewed pull requests, which decides whether tag-only publishing gives more than direct push to main, is a repository-host setting
- Which accounts or apps hold write access to the repository, and so can push tags, is not visible in the source

**Prüfung durch den Betreiber (ohne Prüfverkehr):** Owner, read-only, in the GitHub repository settings: (1) Rules > Rulesets: check for an active tag ruleset that targets refs/tags/v* and restricts creation, update and deletion to a named bypass list, and record its enforcement status. (2) Check the main branch ruleset or protection for required pull-request reviews, and whether admins can bypass it. (3) Settings > Collaborators and teams, plus installed GitHub Apps with contents: write: list who can push tags. (4) Settings > Environments: confirm that no environment is attached to the publish or chart jobs (the source shows none). Push no tags and trigger no workflows. If (1) is missing while (2) requires reviews, the finding holds: any writer can publish an unreviewed commit as a versioned image or chart. Durable fix: a v* tag ruleset limited to release managers, plus a protected 'release' environment with required reviewers or a deployment tag rule, referenced by the publish and chart jobs. A merge-base ancestry check in ci.yml helps only as defense in depth, because the tagged commit can remove it.


## NV-4: GitLab branch pipelines log in with the registry push credential and write to the same image repository, staging tag and build cache as releases

Fingerprint: `ci-gitlab-branch-pipelines-hold-release-registry-push`

In .gitlab-ci.yml, every branch pipeline (workflow.rules line 13; .branch-rules line 75) runs the job 'image branch' (line 224). That job extends .image and .docker, whose before_script (line 182) logs in with $DOCKER_USERNAME/$DOCKER_PASSWORD. Without $DOCKER_REGISTRY it falls back to CI_REGISTRY_USER/CI_REGISTRY_PASSWORD and $CI_REGISTRY_IMAGE (lines 178-181). The job pushes $IMAGE:$TAG (line 222) to the same repository, $DOCKER_REGISTRY/community/$SERVICE (line 25), that 'image release' uses. The release pushes the X.Y.Z tags that the Helm chart pulls as <registry>/<repository>/<name>:<appVersion> (_helpers.tpl line 9, values.yaml registry docker.edu-sharing.com, repository community). The branch main pushes :main, which staging redeploys through delete-pod with pullPolicy Always (.gitlab/deploy-staging.yml line 7; values.yaml line 34). Branch builds also write the shared :buildcache with mode=max (line 214), and release builds read it through --cache-from (line 213). Branch tags come from CI_COMMIT_REF_SLUG, which turns dots into dashes, so a branch name cannot produce X.Y.Z directly. A branch named 'buildcache', however, produces the slug 'buildcache' and overwrites the cache reference that releases read. The bigger point is that the branch job needs the push credential, so it cannot be a protected variable unless branch builds stop pushing. If it is not protected, anyone who may push a non-protected branch controls that branch's .gitlab-ci.yml and can use the credential to push any tag (X.Y.Z, main) or a crafted cache manifest without review. Whether the variable is protected, whether tags are protected or immutable in the registry, and which roles may push branches are hosted facts. The source does not show them.

**Grundursache (beansprucht):** One registry identity and one image repository serve both unreviewed branch pipelines and protected release and staging pipelines. Only tag naming keeps them apart, not credential scoping or protected container tags. Release builds trust a registry cache (:buildcache) that every branch build writes, including a branch whose slug is 'buildcache'.

**Spur:**

1. `.gitlab-ci.yml:13` (entrypoint, workflow.rules): Any pushed branch creates a pipeline from that branch's own .gitlab-ci.yml
2. `.gitlab-ci.yml:75` (propagation, .branch-rules): The 'image branch' rule matches every branch (only schedules are excluded)
3. `.gitlab-ci.yml:182` (propagation, .docker.before_script): docker login with $DOCKER_PASSWORD, or with CI_REGISTRY_PASSWORD when DOCKER_REGISTRY is unset (lines 178-181), inside the branch job
4. `.gitlab-ci.yml:214` (propagation, .image.script): Branch builds write --cache-to $IMAGE:buildcache (mode=max); release builds read it via --cache-from (line 213)
5. `deploy/helm/compendious-text-generator/templates/_helpers.tpl:9` (propagation, kompendium.image): The chart pulls <registry>/<repository>/<name>:<tag or appVersion> from the same repository
6. `.gitlab-ci.yml:222` (sink, .image.script): docker image push $IMAGE:$TAG with the shared credential

**Belege:**

- `.gitlab-ci.yml:25`: IMAGE ($DOCKER_REGISTRY/community/$SERVICE) is shared by the branch and release jobs
- `.gitlab-ci.yml:205`: TAG is the version for vX.Y.Z tags, otherwise CI_COMMIT_REF_SLUG (a branch named 'buildcache' yields the tag buildcache)
- `.gitlab-ci.yml:224`: 'image branch' extends .image with .branch-rules
- `.gitlab-ci.yml:228`: 'image release' uses the same .image script, credential and cache reference
- `.gitlab/deploy-staging.yml:7`: Staging redeploys after 'image branch' on main via delete-pod
- `deploy/helm/compendious-text-generator/values.yaml:34`: global.image.pullPolicy Always, so restarted pods pull whatever currently sits under the tag

**Offene Fragen (Blocker):**

- Whether DOCKER_PASSWORD and DOCKER_USERNAME are protected CI/CD variables is a hosted GitLab setting not visible in source (a protected variable would make branch pushes fail rather than succeed)
- Whether docker.edu-sharing.com/community/compendious-text-generator (or the GitLab registry when the fallback is used) enforces protected or immutable tags for X.Y.Z, main and buildcache is not visible
- Which project roles may push non-protected branches, and whether main is a protected branch, is not visible
- The owner declined all local execution for this run, so even the offline pipeline-resolution check could not be run

**Nächster lokaler Schritt (begrenzt, offline):** Offline only, no GitLab API, registry or network: parse .gitlab-ci.yml and .gitlab/deploy-staging.yml with a YAML parser in a scratch copy, resolve 'extends' for 'image branch' and 'image release', and confirm that both resolve to the same before_script (docker login with DOCKER_PASSWORD or the CI_REGISTRY_PASSWORD fallback), the same --cache-from/--cache-to ref $IMAGE:buildcache, and docker image push $IMAGE:$TAG. Confirm that the 'image branch' rules match CI_COMMIT_BRANCH='feature-x' and CI_COMMIT_BRANCH='buildcache'. Compute the TAG expression for those inputs (expected feature-x and buildcache).

**Prüfung durch den Betreiber (ohne Prüfverkehr):** Owner observes, without pushing anything: (1) in GitLab Settings > CI/CD > Variables, whether DOCKER_REGISTRY, DOCKER_USERNAME and DOCKER_PASSWORD are marked Protected, and the scope of that registry account; (2) in Settings > Repository > Protected branches, which roles may push non-protected branches, and whether main is protected; (3) in the registry (docker.edu-sharing.com, and the GitLab container registry protection rules if the fallback is used), whether tags matching X.Y.Z, main and buildcache are protected or immutable against this credential. If the variable is unprotected and the tags are mutable, the finding stands. Fix: a branch-only repository or path with its own credential, a release and main credential that is protected and limited to protected refs, protected or immutable tags in the registry, and release builds that do not --cache-from a cache writable by branch builds (a separate release-only cache ref, or no registry cache for releases).

