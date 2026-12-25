variable "region" {
  type    = string
  default = "us-west-2"
}

variable "domain_name" {
  type    = string
  default = "litellm.viharchokshi.com"
}

# Pinned by digest (ADR-012: unmodified upstream image). Update deliberately, never to a moving tag.
variable "litellm_image" {
  type    = string
  default = "ghcr.io/berriai/litellm@sha256:77a5829661ef3bcf03ba661ce9e59668ceaab6e1d1dc6dc52b14811209c43110"
}

variable "desired_count" {
  type    = number
  default = 1
}

# Set to false only to run the keyless plumbing-test config (no models, no provider secrets), for example
# when rebuilding before the OpenAI and Gemini keys exist in Secrets Manager.
variable "provider_keys_stored" {
  type    = bool
  default = true
}
