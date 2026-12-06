{{- define "muk.name" -}}{{ .Release.Name }}{{- end -}}
{{- define "muk.labels" -}}
app.kubernetes.io/name: muk-backoffice
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end -}}
{{- define "muk.env" -}}
- {name: MUK_PRESET, value: {{ .Values.preset | quote }}}
- {name: MUK_DEMO_MODE, value: {{ .Values.demoMode | quote }}}
- {name: MUK_DATA_DIR, value: /srv/data}
{{- if .Values.ollama.enabled }}
- {name: MUK_OLLAMA_URL, value: "http://{{ include "muk.name" . }}-ollama:11434"}
- {name: MUK_TEXT_MODEL, value: {{ .Values.ollama.textModel | quote }}}
- {name: MUK_VISION_MODEL, value: {{ .Values.ollama.visionModel | quote }}}
{{- end }}
{{- if .Values.postgres.enabled }}
- name: POSTGRES_PASSWORD
  valueFrom: {secretKeyRef: {name: {{ .Values.existingSecret }}, key: POSTGRES_PASSWORD}}
- name: MUK_DATABASE_URL
  value: "postgresql+psycopg://muk:$(POSTGRES_PASSWORD)@{{ include "muk.name" . }}-postgres:5432/muk"
{{- end }}
{{- end -}}
{{- define "muk.securityContext" -}}
securityContext:
  runAsNonRoot: true
  runAsUser: 10001
  allowPrivilegeEscalation: false
  readOnlyRootFilesystem: true
  capabilities: {drop: [ALL]}
{{- end -}}
