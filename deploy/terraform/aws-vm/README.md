# AWS VM module

One encrypted EC2 instance in the business's own AWS account, for businesses without a suitable
office machine. No inbound ports, SSM for admin access, daily EBS snapshots kept 14 days, and an
optional Bedrock permission for the opt-in Claude route.

```bash
aws ssm put-parameter --name /muk-backoffice/env --type SecureString --value file://.env
terraform init && terraform apply -var repo_ref=v0.1.0
```

`terraform validate` runs in CI; an `apply` needs an AWS account and is not part of CI.
