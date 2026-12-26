variable "region" {
  type    = string
  default = "us-west-2"
}

variable "domain_name" {
  type    = string
  default = "omd.viharchokshi.com"
}

# REQUIRED, no default on purpose. OpenMetadata ships with a well-known first admin login, so the
# load balancer must not be open to the whole internet until that password has been changed.
# Example (kept out of git): allowed_cidrs = ["203.0.113.7/32"]
variable "allowed_cidrs" {
  type        = list(string)
  description = "CIDR blocks allowed to reach the HTTPS listener"
  validation {
    condition     = length(var.allowed_cidrs) > 0
    error_message = "Give at least one CIDR block."
  }
}

# Upstream image, unmodified. Pin deliberately; OpenMetadata runs database migrations on start-up, so
# downgrades are not supported. Verify the tag exists before changing it.
variable "omd_image" {
  type    = string
  default = "docker.io/openmetadata/server:2.0.11"
}

variable "db_instance_class" {
  type    = string
  default = "db.t4g.small"
}

variable "search_instance_type" {
  type    = string
  default = "t3.medium.search"
}

# The OpenSearch service-linked role is account-wide and only one can exist. Set false if it already exists.
variable "create_opensearch_service_linked_role" {
  type    = bool
  default = true
}

# Stays 0 until the stack is applied and the certificate validated; set 1 to start the server.
variable "desired_count" {
  type    = number
  default = 0
}

# Upstream OpenMetadata ingestion image (Airflow with the OpenMetadata pipeline plugin), same version as the server.
variable "ingestion_image" {
  type    = string
  default = "docker.io/openmetadata/ingestion:2.0.11"
}

# Buckets the ingestion task role may read. Empty means no S3 access at all. Read-only, list and get only.
variable "s3_read_bucket_arns" {
  type        = list(string)
  description = "Bucket ARNs (arn:aws:s3:::name) the ingestion can read"
  default     = []
}

# Lets the catalog see every bucket in the account: list the buckets, find their regions, list their objects, and
# read CloudWatch bucket-size metrics. It does NOT allow reading object contents; that stays limited to
# s3_read_bucket_arns above. Needed because the S3 connector's test connection lists all buckets.
variable "s3_catalog_all_buckets" {
  type    = bool
  default = false
}
