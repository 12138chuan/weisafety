# 把 Node 版生成的自签证书（PFX）转成 Python ssl 能用的 PEM（cert + key）
#
# Python 的 ssl 只认 PEM，不认 PFX；.NET 又没有直接导出 PEM 私钥的接口，
# 所以这里把 RSA 参数按 PKCS#1 组装成 DER，再包成 PEM。
#
# 用法：powershell -NoProfile -ExecutionPolicy Bypass -File pfx2pem.ps1

param(
  [string]$Pfx = (Join-Path $PSScriptRoot '..\..\server\cert\cert.pfx'),
  [string]$Pass = 'weian-clinic',
  [string]$OutDir = (Join-Path $PSScriptRoot '..\cert')
)

$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

function Add-Tlv([System.Collections.Generic.List[byte]]$list, [byte]$tag, [byte[]]$data) {
  $list.Add($tag)
  $len = $data.Length
  if ($len -lt 128) {
    $list.Add([byte]$len)
  } else {
    $tmp = [System.Collections.Generic.List[byte]]::new()
    $l = $len
    while ($l -gt 0) { $tmp.Insert(0, [byte]($l -band 0xFF)); $l = $l -shr 8 }
    $list.Add([byte](0x80 -bor $tmp.Count))
    $list.AddRange($tmp)
  }
  $list.AddRange($data)
}

function ConvertTo-DerInt([byte[]]$be) {
  # 去掉前导 0，最高位为 1 时补一个 0（DER INTEGER 是有符号的）
  $i = 0
  while ($i -lt $be.Length - 1 -and $be[$i] -eq 0) { $i++ }
  $v = [byte[]]$be[$i..($be.Length - 1)]
  if ($v[0] -band 0x80) { $v = [byte[]](,@(0)) + $v }
  return $v
}

function Reverse-Bytes([byte[]]$a) {
  $b = [byte[]]::new($a.Length)
  for ($i = 0; $i -lt $a.Length; $i++) { $b[$i] = $a[$a.Length - 1 - $i] }
  return $b
}

if (-not (Test-Path $Pfx)) { throw "找不到 PFX：$Pfx" }

$cert = [System.Security.Cryptography.X509Certificates.X509Certificate2]::new($Pfx, $Pass)
$rsa = [System.Security.Cryptography.X509Certificates.RSACertificateExtensions]::GetRSAPrivateKey($cert)
if (-not $rsa) { throw '这个 PFX 里没有私钥' }
$p = $rsa.ExportParameters($true)

# Modulus / Exponent 是大端；D/P/Q/DP/DQ/InverseQ 是小端，要反转
$seq = [System.Collections.Generic.List[byte]]::new()
Add-Tlv $seq 0x02 ([byte[]](0x00))            # version = 0
Add-Tlv $seq 0x02 (ConvertTo-DerInt $p.Modulus)
Add-Tlv $seq 0x02 (ConvertTo-DerInt $p.Exponent)
Add-Tlv $seq 0x02 (ConvertTo-DerInt (Reverse-Bytes $p.D))
Add-Tlv $seq 0x02 (ConvertTo-DerInt (Reverse-Bytes $p.P))
Add-Tlv $seq 0x02 (ConvertTo-DerInt (Reverse-Bytes $p.Q))
Add-Tlv $seq 0x02 (ConvertTo-DerInt (Reverse-Bytes $p.DP))
Add-Tlv $seq 0x02 (ConvertTo-DerInt (Reverse-Bytes $p.DQ))
Add-Tlv $seq 0x02 (ConvertTo-DerInt (Reverse-Bytes $p.InverseQ))

$der = [System.Collections.Generic.List[byte]]::new()
Add-Tlv $der 0x30 $seq.ToArray()

$keyPem = "-----BEGIN RSA PRIVATE KEY-----`r`n" +
  [Convert]::ToBase64String($der.ToArray()) +
  "`r`n-----END RSA PRIVATE KEY-----`r`n"
$certPem = "-----BEGIN CERTIFICATE-----`r`n" +
  [Convert]::ToBase64String($cert.GetRawCertData()) +
  "`r`n-----END CERTIFICATE-----`r`n"

# 私钥文件尽量收紧权限（Windows 上用 ACL 太啰嗦，这里只做提示）
[IO.File]::WriteAllText((Join-Path $OutDir 'key.pem'), $keyPem, (New-Object System.Text.UTF8Encoding($false)))
[IO.File]::WriteAllText((Join-Path $OutDir 'cert.pem'), $certPem, (New-Object System.Text.UTF8Encoding($false)))

Write-Host ("[pfx2pem] ok -> " + (Join-Path $OutDir 'cert.pem') + " + key.pem")
