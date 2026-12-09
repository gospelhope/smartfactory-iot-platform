resource "aws_vpc" "ml" {
  cidr_block           = "10.40.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = "${local.name}-ml" }
}
resource "aws_subnet" "private" {
  count                   = 2
  vpc_id                  = aws_vpc.ml.id
  cidr_block              = cidrsubnet(aws_vpc.ml.cidr_block, 8, count.index)
  availability_zone       = data.aws_availability_zones.available.names[count.index]
  map_public_ip_on_launch = false
  tags                    = { Name = "${local.name}-private-${count.index + 1}" }
}
resource "aws_subnet" "public" {
  count                   = 2
  vpc_id                  = aws_vpc.ml.id
  cidr_block              = cidrsubnet(aws_vpc.ml.cidr_block, 8, count.index + 10)
  availability_zone       = data.aws_availability_zones.available.names[count.index]
  map_public_ip_on_launch = false
  tags                    = { Name = "${local.name}-reserved-public-${count.index + 1}" }
}
resource "aws_internet_gateway" "public" { vpc_id = aws_vpc.ml.id }
resource "aws_route_table" "public" {
  vpc_id = aws_vpc.ml.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.public.id
  }
}
resource "aws_route_table_association" "public" {
  count          = 2
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}
resource "aws_route_table" "private" { vpc_id = aws_vpc.ml.id }
resource "aws_route_table_association" "private" {
  count          = 2
  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private.id
}
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.ml.id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.private.id]
}
resource "aws_security_group" "ml" {
  name        = "${local.name}-ml"
  description = "Private model jobs; no internet ingress"
  vpc_id      = aws_vpc.ml.id
  ingress {
    description = "Job internal communication"
    from_port   = 0
    to_port     = 65535
    protocol    = "tcp"
    self        = true
  }
  egress {
    from_port       = 443
    to_port         = 443
    protocol        = "tcp"
    prefix_list_ids = [aws_vpc_endpoint.s3.prefix_list_id]
  }
  egress {
    from_port = 0
    to_port   = 65535
    protocol  = "tcp"
    self      = true
  }
}
