output "admin_password" {
  description = "Password of the first admin user. Read it with: terraform output -raw admin_password"
  value       = random_password.admin.result
  sensitive   = true
}
