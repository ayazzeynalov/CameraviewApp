# A short exercise, not part of the application: a network, a firewall and one small VM.
# Create it, look at it, and remove it right away with "terraform destroy".

terraform {
  required_version = ">= 1.9"

  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 5.16" }
    tls     = { source = "hashicorp/tls", version = "~> 4.4" }
  }
}

# Signs in with "az login" and reads the subscription from ARM_SUBSCRIPTION_ID.
provider "azurerm" {
  features {}
  resource_provider_registrations = "none"
}

variable "location" {
  description = "Azure for Students allows only a few regions, and small VM sizes differ between them."
  type        = string
  default     = "belgiumcentral"
}

variable "vm_size" {
  type    = string
  default = "Standard_D2as_v4"
}

resource "azurerm_resource_group" "demo" {
  name     = "rg-cameraview-demo"
  location = var.location
  tags     = { purpose = "terraform-exercise" }
}

resource "azurerm_virtual_network" "demo" {
  name                = "vnet-demo"
  resource_group_name = azurerm_resource_group.demo.name
  location            = azurerm_resource_group.demo.location
  address_space       = ["10.20.0.0/16"]
}

resource "azurerm_subnet" "vm" {
  name                            = "snet-vm"
  resource_group_name             = azurerm_resource_group.demo.name
  virtual_network_name            = azurerm_virtual_network.demo.name
  address_prefixes                = ["10.20.1.0/24"]
  default_outbound_access_enabled = false
}

resource "azurerm_network_security_group" "vm" {
  name                = "nsg-vm"
  resource_group_name = azurerm_resource_group.demo.name
  location            = azurerm_resource_group.demo.location

  # Azure already blocks the internet by default. This also blocks the rest of the network.
  security_rule {
    name                       = "deny-all-inbound"
    priority                   = 4096
    direction                  = "Inbound"
    access                     = "Deny"
    protocol                   = "*"
    source_address_prefix      = "*"
    source_port_range          = "*"
    destination_address_prefix = "*"
    destination_port_range     = "*"
  }
}

resource "azurerm_subnet_network_security_group_association" "vm" {
  subnet_id                 = azurerm_subnet.vm.id
  network_security_group_id = azurerm_network_security_group.vm.id
}

resource "azurerm_network_interface" "vm" {
  name                = "nic-vm"
  resource_group_name = azurerm_resource_group.demo.name
  location            = azurerm_resource_group.demo.location

  # No public IP: it would cost money and expose the VM. "az vm run-command" works without one.
  ip_configuration {
    name                          = "internal"
    subnet_id                     = azurerm_subnet.vm.id
    private_ip_address_allocation = "Dynamic"
  }
}

# Azure requires a key even though nobody can connect over SSH here.
resource "tls_private_key" "vm" {
  algorithm = "RSA"
  rsa_bits  = 4096
}

resource "azurerm_linux_virtual_machine" "vm" {
  name                  = "vm-demo"
  resource_group_name   = azurerm_resource_group.demo.name
  location              = azurerm_resource_group.demo.location
  size                  = var.vm_size
  admin_username        = "azureuser"
  network_interface_ids = [azurerm_network_interface.vm.id]

  admin_ssh_key {
    username   = "azureuser"
    public_key = tls_private_key.vm.public_key_openssh
  }

  # An ephemeral disk lives on the VM host and costs nothing.
  os_disk {
    caching              = "ReadOnly"
    storage_account_type = "Standard_LRS"

    diff_disk_settings {
      option = "Local"
    }
  }

  source_image_reference {
    publisher = "Canonical"
    offer     = "ubuntu-24_04-lts"
    sku       = "minimal"
    version   = "latest"
  }

  # The firewall has to be in place before the VM starts.
  depends_on = [azurerm_subnet_network_security_group_association.vm]
}

output "vm_private_ip" {
  value = azurerm_network_interface.vm.private_ip_address
}
