{{- /*
Eigene Helper nur für das, was die edu-sharing Common Lib nicht kennt (Deployment-Vorgaben der IT, Kapitel 2):
Namen, Labels der Updater, ConfigMaps, PVCs und die Pod-Spec. Name, Labels der API und Image kommen aus der Lib
(edusharing_common_lib.names.name, .labels, .labels.app, .images.image).
*/}}

{{/* Image aller Container: <registry>/<repository>/<name>:<tag>, Tag leer: appVersion */}}
{{- define "kompendium.image" -}}
{{- include "edusharing_common_lib.images.image" . }}{{ .Values.image.name }}:{{ .Values.image.tag | default .Chart.AppVersion }}
{{- end }}

{{/* Labels der API und ihr Selektor: labels.app der Lib und die Komponente */}}
{{- define "kompendium.apiSelector" -}}
{{ include "edusharing_common_lib.labels.app" . }}
app.kubernetes.io/component: api
{{- end }}

{{/*
Labels eines Updaters (CronJob, Job, Deployment und ihre Pods): app.kubernetes.io/name, aber nicht app (Vorgabe der
IT), sonst wären sie Endpunkte des Service und fielen unter die NetworkPolicy der API.
Aufruf: (dict "root" $ "component" "zim-updater")
*/}}
{{- define "kompendium.updaterSelector" -}}
app.kubernetes.io/name: {{ include "edusharing_common_lib.names.name" .root }}
app.kubernetes.io/instance: {{ .root.Release.Name }}
app.kubernetes.io/component: {{ .component }}
{{- end }}
{{- define "kompendium.updaterLabels" -}}
{{ include "kompendium.updaterSelector" . }}
{{ include "edusharing_common_lib.labels.version" .root }}
helm.sh/chart: {{ include "edusharing_common_lib.names.chart" .root }}
app.kubernetes.io/managed-by: {{ .root.Release.Service }}
{{- end }}

{{/* Name der gemeinsamen und der API-ConfigMap */}}
{{- define "kompendium.envConfigMap" -}}
{{- printf "%s-env" (include "edusharing_common_lib.names.name" . | trunc 59 | trimSuffix "-") }}
{{- end }}
{{- define "kompendium.apiEnvConfigMap" -}}
{{- printf "%s-api-env" (include "edusharing_common_lib.names.name" . | trunc 55 | trimSuffix "-") }}
{{- end }}

{{/* Kubernetes-Name eines Updaters aus seinem Schlüssel in den Values (zimUpdater -> zim-updater) */}}
{{- define "kompendium.updaterKind" -}}
{{- . | kebabcase }}
{{- end }}

{{/* Ressourcenname eines Updaters, höchstens 52 Zeichen (Grenze eines CronJobs). Aufruf: (dict "root" $ "key" "zimUpdater") */}}
{{- define "kompendium.updaterName" -}}
{{- $kind := include "kompendium.updaterKind" .key }}
{{- printf "%s-%s" (include "edusharing_common_lib.names.name" .root | trunc (int (sub 51 (len $kind))) | trimSuffix "-") $kind }}
{{- end }}

{{/* Betriebsart der Updater; alles außer deployment gilt als cronjob */}}
{{- define "kompendium.updaterMode" -}}
{{- ternary "deployment" "cronjob" (eq .Values.updaters.mode "deployment") }}
{{- end }}

{{/* Name des PVC eines Volumes. Aufruf: (dict "root" $ "volume" "zim") */}}
{{- define "kompendium.claimName" -}}
{{- $p := index .root.Values.persistence .volume }}
{{- if $p.existingClaim }}
{{- $p.existingClaim }}
{{- else }}
{{- printf "%s-%s" (include "edusharing_common_lib.names.name" .root | trunc 57 | trimSuffix "-") .volume }}
{{- end }}
{{- end }}

{{/* Name der Templates-ConfigMap */}}
{{- define "kompendium.templatesConfigMap" -}}
{{- if .Values.templates.files }}
{{- printf "%s-templates" (include "edusharing_common_lib.names.name" . | trunc 53 | trimSuffix "-") }}
{{- else }}
{{- .Values.templates.configMap }}
{{- end }}
{{- end }}

{{/* Annotationen jedes Pods: podAnnotations, mit global.annotations gemischt (merge nur mit deepCopy) */}}
{{- define "kompendium.podAnnotations" -}}
{{- with merge (deepCopy (.Values.podAnnotations | default dict)) (.Values.global.annotations | default dict) }}
{{- toYaml . }}
{{- end }}
{{- end }}

{{/* Felder jedes Pods: Pull-Secrets, Service-Links, Service-Account, Sicherheit, Platzierung */}}
{{- define "kompendium.podCommon" -}}
{{- with .Values.global.image.pullSecrets }}
imagePullSecrets:
  {{- toYaml . | nindent 2 }}
{{- end }}
enableServiceLinks: {{ .Values.enableServiceLinks }}
automountServiceAccountToken: {{ .Values.automountServiceAccountToken }}
{{- with merge (deepCopy (.Values.podSecurityContext | default dict)) (.Values.global.security | default dict) }}
securityContext:
  {{- toYaml . | nindent 2 }}
{{- end }}
{{- with .Values.tolerations }}
tolerations:
  {{- toYaml . | nindent 2 }}
{{- end }}
{{- with .Values.nodeAffinity }}
affinity:
  nodeAffinity:
    {{- toYaml . | nindent 4 }}
{{- end }}
{{- end }}

{{/*
Pod-Spec eines Updaters, für Deployment, CronJob und den Job der Installation.
Aufruf: (dict "root" $ "key" "zimUpdater" "updater" $u "loop" true|false)
*/}}
{{- define "kompendium.updaterPodSpec" -}}
{{- $root := .root }}
{{- $u := .updater }}
{{- include "kompendium.podCommon" $root | trim }}
containers:
  - name: {{ include "kompendium.updaterKind" .key }}
    image: {{ include "kompendium.image" $root }}
    imagePullPolicy: {{ $root.Values.global.image.pullPolicy }}
    {{- $command := $u.command }}
    {{- if .loop }}
    {{- $command = append $u.command "--loop" }}
    {{- end }}
    command:
      {{- toYaml $command | nindent 6 }}
    envFrom:
      - configMapRef:
          name: {{ include "kompendium.envConfigMap" $root }}
    {{- $env := merge (deepCopy ($u.env | default dict)) ($root.Values.updaters.env | default dict) }}
    {{- with $env }}
    env:
      {{- range $name, $value := . }}
      - name: {{ $name }}
        value: {{ $value | toString | quote }}
      {{- end }}
    {{- end }}
    {{- with $root.Values.securityContext }}
    securityContext:
      {{- toYaml . | nindent 6 }}
    {{- end }}
    resources:
      {{- toYaml ($u.resources | default $root.Values.updaters.resources) | nindent 6 }}
    volumeMounts:
      - name: tmp
        mountPath: {{ $root.Values.updaters.tmpEmptyDir.mountPath }}
      {{- range $u.volumes }}
      - name: {{ . }}
        mountPath: {{ (index $root.Values.persistence .).mountPath }}
        {{- if has . ($u.readOnlyVolumes | default list) }}
        readOnly: true
        {{- end }}
      {{- end }}
volumes:
  - name: tmp
    emptyDir:
      sizeLimit: {{ $root.Values.updaters.tmpEmptyDir.sizeLimit }}
  {{- range $u.volumes }}
  - name: {{ . }}
    persistentVolumeClaim:
      claimName: {{ include "kompendium.claimName" (dict "root" $root "volume" .) }}
      {{- if has . ($u.readOnlyVolumes | default list) }}
      readOnly: true
      {{- end }}
  {{- end }}
{{- end }}
