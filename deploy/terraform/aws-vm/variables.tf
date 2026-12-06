variable "name" {
  description = "Name prefix for every resource (one install per business)."
  type        = string
  default     = "muk-backoffice"
}

variable "region" {
  description = "AWS region. ap-south-1 (Mumbai) keeps data in India."
  type        = string
  default     = "ap-south-1"
}

variable "instance_type" {
  description = "CPU-only default. Use g6.xlarge for a GPU and faster documents."
  type        = string
  default     = "m7i.2xlarge"
}

variable "disk_gb" {
  description = "Encrypted root volume size: OS, Docker images, models and documents."
  type        = number
  default     = 120
}

variable "repo_url" {
  description = "Git URL of this repository."
  type        = string
  default     = "https://github.com/mohammedusamakazi/muk-backoffice-agents.git"
}

variable "repo_ref" {
  description = "Tag or commit to install. Pin a release tag in production."
  type        = string
  default     = "main"
}

variable "env_ssm_parameter" {
  description = "Name of a SecureString SSM parameter holding the .env file. Create it before apply."
  type        = string
  default     = "/muk-backoffice/env"
}

variable "enable_bedrock" {
  description = "Allow the instance role to call Claude on Amazon Bedrock (opt-in cloud route)."
  type        = bool
  default     = false
}

variable "tags" {
  type    = map(string)
  default = {}
}
