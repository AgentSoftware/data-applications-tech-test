{{/*
Expand the name of the chart.
*/}}
{{- define "psc-pipeline.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Create a default fully qualified app name.
We truncate at 63 chars because some Kubernetes name fields are limited to this (by the DNS naming spec).
If release name contains chart name it will be used as a full name.
*/}}
{{- define "psc-pipeline.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{/*
Create chart name and version as used by the chart label.
*/}}
{{- define "psc-pipeline.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Common labels
*/}}
{{- define "psc-pipeline.labels" -}}
helm.sh/chart: {{ include "psc-pipeline.chart" . }}
{{ include "psc-pipeline.selectorLabels" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/*
Selector labels
*/}}
{{- define "psc-pipeline.selectorLabels" -}}
app.kubernetes.io/name: {{ include "psc-pipeline.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/*
Create the name of the service account to use
*/}}
{{- define "psc-pipeline.serviceAccountName" -}}
{{- if .Values.serviceAccount.create }}
{{- default (include "psc-pipeline.fullname" .) .Values.serviceAccount.name }}
{{- else }}
{{- default "default" .Values.serviceAccount.name }}
{{- end }}
{{- end }}

{{/*
The database host. The bundled Postgres Service is named the way the groundhog2k chart names it
(its "postgres.fullname"): <release>-postgres, or just <release> if that already contains "postgres".
*/}}
{{- define "psc-pipeline.databaseHost" -}}
{{- if .Values.database.host }}
{{- .Values.database.host }}
{{- else if .Values.postgres.enabled }}
{{- if .Values.postgres.fullnameOverride }}
{{- .Values.postgres.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else if contains "postgres" .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-postgres" .Release.Name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- else }}
{{- fail "postgres.enabled is false: set database.host" }}
{{- end }}
{{- end }}

{{/*
The database Secret's name. On a real install (when the cluster can be reached), fail early with a
clear message if it doesn't exist, instead of leaving pods stuck in CreateContainerConfigError.
`helm template` can't reach a cluster, so the check is skipped there.
*/}}
{{- define "psc-pipeline.databaseSecret" -}}
{{- $name := required "database.existingSecret is required: create the database Secret first (see values.yaml)" .Values.database.existingSecret }}
{{- $clusterReachable := lookup "v1" "ServiceAccount" .Release.Namespace "default" }}
{{- if and $clusterReachable (not (lookup "v1" "Secret" .Release.Namespace $name)) }}
{{- fail (printf "Secret %q not found in namespace %q: create it before installing (see values.yaml)" $name .Release.Namespace) }}
{{- end }}
{{- $name }}
{{- end }}
