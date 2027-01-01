# KNFSD File Cache — Troubleshooting

🌐 **Language / 言語**: [日本語](troubleshooting.md) | English

> All issues below were encountered during real testing in ap-northeast-1 + FSx for ONTAP + arm64 (2026-07-22).

---

## Deployment Issues

### proxy-startup.sh fails with "Connect timeout on endpoint URL"

| Cause | KNFSD instance cannot reach EC2 API |
|-------|------|
| Fix | Assign Public IP (`assign_public_ip = true`), add NAT Gateway, or add EC2 VPC Interface Endpoint |

### "Detected 0 devices: ERROR: No storage devices found"

| Cause | `CACHEFILESD_DISK_TYPE` SSM param is missing or wrong value |
|-------|------|
| Fix | Set `CACHEFILESD_DISK_TYPE = "local-nvme"` (with **hyphen**, not underscore) |

Valid values: `local-nvme` (instance store NVMe) or `ebs` (attached EBS volumes)

### "mount.nfs: an incorrect mount option was specified"

| Cause | SSM parameters for NFS mount options have empty values |
|-------|------|
| Fix | Ensure `NCONNECT`, `ACDIRMIN/MAX`, `ACREGMIN/MAX`, `RSIZE`, `WSIZE` have numeric values. Terraform creates these automatically. |

### Packer build SSH timeout

| Cause | Subnet has `MapPublicIpOnLaunch=false` |
|-------|------|
| Fix | Add `-var 'ASSOCIATE_PUBLIC_IP_ADDRESS=true'` to packer build command |

---

## NFS Mount Issues

### "No such file or directory" when client mounts

| Cause | `knfsd-fsidd` not running (FSID daemon required for NFS re-export) |
|-------|------|
| Fix | Let `proxy-startup.sh` complete fully. Check: `systemctl status knfsd-fsidd` |

### "access denied by server"

| Possible Cause | Fix |
|----------------|-----|
| Missing UDP SG rules | Add UDP 111, 2049, 20048 to Security Group |
| Export CIDR mismatch | Check `EXPORT_CIDR` SSM parameter matches client subnet |
| `secure` option blocking | Terraform sets `insecure` by default |

Required ports (TCP **and** UDP): 111 (portmapper), 2049 (NFS), 20048 (mountd)

### "Stale file handle"

| Cause | KNFSD proxy NFS server was restarted, invalidating file handles |
|-------|------|
| Fix | `sudo umount -l /mnt/knfsd && sudo mount -t nfs -o vers=3 <IP>:/vol1 /mnt/knfsd` |

> Stale handles do NOT occur during normal operation. Only when proxy is reconfigured/restarted.

---

## Cache Issues

### No speedup on repeated reads

Check in order:
1. Instance type has NVMe? (`lsblk | grep nvme`)
2. NVMe mounted at `/var/cache/fscache`? (`mount | grep fscache`)
3. Source mount has `fsc` option? (`mount | grep fsc`)
4. Client page cache dropped before test? (`echo 3 > /proc/sys/vm/drop_caches`)

> Even without FS-Cache (L2 NVMe), **L1 Page Cache (RAM) provides 32x speedup** for files that fit in memory.

### FS-Cache stats all zeros

| Cause | Source NFS mount missing `fsc` option |
|-------|------|
| Fix | `proxy-startup.sh` adds `fsc` automatically. For manual mount: `mount -o vers=3,fsc ...` |

---

## Dual-Path (KNFSD + S3 AP)

### S3 AP-written files not visible via KNFSD

| Cause | NFS attribute cache delay (acregmax, default 60s) |
|-------|------|
| Fix | Set `acregmax = 10` in terraform.tfvars for faster S3 AP → NFS visibility |

### KNFSD-written files not visible via S3 AP

| Cause | Write-through sync timing |
|-------|------|
| Fix | Run `sync` after NFS write, wait 2-3 seconds, then S3 AP GetObject |

---

## Performance Problems
### Throughput Lower Than Expected
| Bottleneck | How to check | Fix |
|------------|--------------|-----|
| FSx throughput limit | CloudWatch `DataReadBytes` | Increase throughput capacity or improve the KNFSD hit ratio |
| Network bandwidth of the KNFSD instance | `sar -n DEV 1 5` (SSM) | Scale up to a larger instance |
| Not enough NFS threads | `cat /proc/fs/nfsd/threads` | Increase `nfs_threads` to 64-128 |
| More clients than NFS threads | Same as above | Add threads or add proxies |
| NVMe IOPS limit | `iostat -x 1 5` (SSM) | Consider i8g (the latest NVMe) |

---

## Known Limitations (Preview)
| Item | Details |
|------|---------|
| SLA | No SLA, because it is in Preview |
| Feature changes | The API and configuration may change before GA |
| Support | GitHub Issues (knfsd-file-cache@amazon.com) |
| NFS version | v3 recommended (re-export stability). v4.x also works but has had less verification |
| Official module | Has an internal path reference problem (the local path of `module.fsid_database`). Use as a Terraform remote source is limited (as of 2026-07) |
| NVMe encryption | Instance store NVMe has hardware-level encryption only. Software-level encryption (dm-crypt) needs an AMI customization. The hardware is wiped when the instance terminates |
| Cache residue | Data stays in the cache after a job ends. For regulated data, terminate the instance to erase the NVMe |

---

## NFS Version Selection
| Aspect | NFSv3 | NFSv4.1 |
|--------|-------|---------|
| Re-export stability | ✅ Mature | △ Edge cases |
| File locking | statd/lockd (separate daemons) | Built into the protocol |
| Ports needed | 111 + 2049 + 20048 (TCP+UDP) | 2049 only (TCP) |
| Performance | Sufficient | Session overhead |
| Encryption | None | krb5p (Kerberos) available |

**Recommendation**: Choose **NFSv3** for KNFSD re-export. If encryption is required, operate only inside the VPC and consider NFSv4.1 + krb5p according to the regulatory requirements.

---

## NFS Thread Tuning
| Number of clients | Recommended threads | Terraform setting |
|:---:|:---:|------|
| 1-10 | 16 | `nfs_threads = 16` (default) |
| 10-50 | 64 | `nfs_threads = 64` |
| 50-200 | 128 | `nfs_threads = 128` |
| 200+ | 256 | `nfs_threads = 256` + add proxies |
