{{- define "docchase.name" -}}{{ .Release.Name }}{{- end -}}
{{- define "docchase.labels" -}}
app.kubernetes.io/name: docchase
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end -}}
{{- define "docchase.env" -}}
- {name: DOCCHASE_PRESET, value: {{ .Values.preset | quote }}}
- {name: DOCCHASE_DEMO_MODE, value: {{ .Values.demoMode | quote }}}
- {name: DOCCHASE_DATA_DIR, value: /srv/data}
{{- if .Values.ollama.enabled }}
- {name: DOCCHASE_OLLAMA_URL, value: "http://{{ include "docchase.name" . }}-ollama:11434"}
- {name: DOCCHASE_TEXT_MODEL, value: {{ .Values.ollama.textModel | quote }}}
- {name: DOCCHASE_VISION_MODEL, value: {{ .Values.ollama.visionModel | quote }}}
{{- end }}
{{- if .Values.postgres.enabled }}
- name: POSTGRES_PASSWORD
  valueFrom: {secretKeyRef: {name: {{ .Values.existingSecret }}, key: POSTGRES_PASSWORD}}
- name: DOCCHASE_DATABASE_URL
  value: "postgresql+psycopg://docchase:$(POSTGRES_PASSWORD)@{{ include "docchase.name" . }}-postgres:5432/docchase"
{{- end }}
{{- end -}}
{{- define "docchase.podSecurityContext" -}}
securityContext:
  runAsNonRoot: true
  runAsUser: {{ . }}
  runAsGroup: {{ . }}
  fsGroup: {{ . }}
  seccompProfile: {type: RuntimeDefault}
{{- end -}}
{{- define "docchase.securityContext" -}}
securityContext:
  runAsNonRoot: true
  runAsUser: 10001
  allowPrivilegeEscalation: false
  readOnlyRootFilesystem: true
  capabilities: {drop: [ALL]}
{{- end -}}
