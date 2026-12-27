output "admin_password" {
  description = "Password of the first admin user. Read it with: terraform output -raw admin_password"
  value       = random_password.admin.result
  sensitive   = true
}

output "grafana_password" {
  description = "Password of the Grafana user admin"
  value       = random_password.grafana.result
  sensitive   = true
}
