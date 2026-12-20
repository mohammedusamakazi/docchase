output "instance_id" {
  description = "Connect with: aws ssm start-session --target <id>"
  value       = aws_instance.this.id
}

output "port_forward_command" {
  description = "Open the app on http://localhost:8000 without any public port."
  value       = "aws ssm start-session --target ${aws_instance.this.id} --document-name AWS-StartPortForwardingSession --parameters portNumber=8000,localPortNumber=8000"
}
