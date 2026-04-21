{{- define "deploy-intel.fullname" -}}
{{- if .Values.fullnameOverride -}}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name "deploy-intel" | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}

{{- define "deploy-intel.labels" -}}
app.kubernetes.io/name: deploy-intel
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{- define "deploy-intel.selectorLabels" -}}
app.kubernetes.io/name: deploy-intel
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "deploy-intel.serviceAccountName" -}}
{{- if .Values.serviceAccount.create -}}
{{ include "deploy-intel.fullname" . }}
{{- else -}}
default
{{- end -}}
{{- end -}}

{{- define "deploy-intel.containerSecurity" -}}
securityContext:
  runAsNonRoot: true
  runAsUser: 10001
  allowPrivilegeEscalation: false
  readOnlyRootFilesystem: true
  capabilities:
    drop: ["ALL"]
{{- end -}}
