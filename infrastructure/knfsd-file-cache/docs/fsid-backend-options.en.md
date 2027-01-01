# KNFSD File Cache — FSID Backend Selection Guide

🌐 **Language / 言語**: [日本語](fsid-backend-options.md) | English

## Background

When KNFSD File Cache re-exports over NFS, each export path needs a unique FSID (File System Identifier). If the FSID is wrong or unstable, clients get `Stale file handle` errors.

There are four ways to manage FSIDs. This project assumes FSx for ONTAP, so it recommends a configuration that takes advantage of the high availability of FSx for ONTAP.

---

## Comparison

| Option | FSID management | Backend | Monthly cost | HA / durability | Multi-node | Fits |
|:---:|------|------|:---:|:---:|:---:|------|
| **A** | knfsd-fsidd (Go) | RDS PostgreSQL (db.t4g.micro) | ~$15 | ✅ RDS Multi-AZ available | ✅ | Production, multi-node |
| **B** | knfsd-fsidd (Go) | Aurora Serverless v2 (0.5 ACU) | ~$5-15 | ✅ Aurora HA | ✅ | Low-cost production |
| **C** | Official Terraform module | RDS (built into the module) | ~$15 | ✅ | ✅ | Fully managed (recommended, with a path problem) |
| **D** | kernel fsidd | SQLite on FSx for ONTAP (NFS) | **$0** | ✅ FSx for ONTAP HA | △ Single node recommended | Test / PoC / single-node production |

---

## Option A: RDS PostgreSQL

```
KNFSD Proxy → knfsd-fsidd (Go) → RDS PostgreSQL (db.t4g.micro)
```

- Deploy the official `deployment/database/` module
- `FSID_MODE=external`
- IAM authentication supported
- Multi-node supported (multiple proxies read the same database)

**Deploy**:

```bash
# 1. database module
cd /tmp/knfsd-file-cache/deployment/database
terraform apply

# 2. KNFSD cluster (specify the database connection with FSID_DATABASE_CONFIG)
```

---

## Option B: Aurora Serverless v2

```
KNFSD Proxy → knfsd-fsidd (Go) → Aurora Serverless v2 (PostgreSQL)
```

- Same connection method as Option A, with cost optimization through Aurora Serverless
- 0.5 ACU when idle (~$0.06/hr)
- Scales automatically during spikes
- Set `FSID_DATABASE_DEPLOY=false` and deploy your own Aurora

**Benefit**: a full RDS instance is oversized for an FSID table that is written to very rarely. Serverless v2 keeps the idle cost to a minimum.

---

## Option C: Official Terraform Module (full set)

```
The official terraform-module-knfsd manages everything
  ├── KNFSD ASG
  ├── RDS PostgreSQL (database sub-module)
  ├── Security Groups
  ├── IAM
  ├── CloudWatch Dashboard
  └── NLB / DNS round-robin
```

- The most complete option
- **However**: because of a Terraform problem with local path references (the `module.fsid_database` path), use as a remote source is limited (as of 2026-07)
- Workaround: `git clone` and run locally, based on `examples/fsx-netapp/`

---

## Option D: SQLite on FSx for ONTAP (Recommended for PoC / single node)

```
KNFSD Proxy → kernel fsidd → SQLite on /srv/nfs/vol1/.knfsd/fsids.sqlite
                                            ↑
                                    FSx for ONTAP (NFS mount)
```

- `FSID_MODE=local`
- Uses the `fsidd` service that ships with the Linux kernel
- Places the SQLite file on an FSx for ONTAP volume
- **Additional cost: $0** (FSx for ONTAP already exists)
- The availability of FSx for ONTAP (99.99% SLA) provides the durability of the SQLite file
- The same FSID mapping is kept after a proxy is replaced

**Configuration**:

```ini
# /etc/nfs.conf (already present in the KNFSD AMI)
[reexport]
sqlitedb=/srv/nfs/vol1/.knfsd/fsids.sqlite
backend_plugin=/lib/libnfsreexport_backends/sqlite.so
```

**Terraform variable**:

```hcl
# terraform.tfvars
fsid_mode = "local"
# proxy-startup.sh starts fsidd after the source mount completes
# The SQLite path is on the mounted NFS → persisted on FSx for ONTAP
```

**Startup order** (managed automatically by proxy-startup.sh):

1. Mount FSx for ONTAP over NFS (`/srv/nfs/vol1/`)
2. Check or create the SQLite directory (`/srv/nfs/vol1/.knfsd/`)
3. Start fsidd (it reads the SQLite file)
4. Start the NFS re-export
5. Clients can mount

**Limitations**:

- SQLite handles concurrent writes poorly → choose A or B if several nodes add new exports at the same time
- fsidd stops together with the source FSx for ONTAP when the source is unreachable (the cache is pointless in that state anyway, so there is no practical harm)
- Customizing the SQLite path requires editing `/etc/nfs.conf` (via user_data or a custom AMI)

---

## Decision Flowchart

```
Multi-node (2+ proxies)?
├── Yes → Option A or B (RDS/Aurora)
│         ├── Lowest cost → B (Aurora Serverless v2)
│         └── Simplicity first → A (RDS t4g.micro)
│
└── No (single node)
    ├── Production? → Option D (SQLite on FSx for ONTAP)
    │                 + the HA of FSx for ONTAP is enough durability
    └── Test? → Option D (simplest, $0 extra)
```

---

## Next Test Plan

Validate Option D (SQLite on FSx for ONTAP) with the following steps:

1. Set `FSID_MODE=local` in the SSM parameter
2. Change the `sqlitedb` path in `/etc/nfs.conf` to `/srv/nfs/vol1/.knfsd/fsids.sqlite` (via user_data)
3. Run proxy-startup.sh and confirm that fsidd starts
4. Mount from a fresh client and confirm that no stale handle occurs
5. Confirm that S3 AP write → NFS read (Dual-Path E2E) works

---

## Related

- KNFSD source: the `[reexport]` section of `/etc/nfs.conf`
- kernel fsidd: introduced in Linux 5.16+, available in 7.1.3-knfsd
- SQLite schema: FSID auto-increment + unique path
- knfsd-fsidd (Go): PostgreSQL (pgx) is the only backend it implements; it has no DynamoDB or SQLite backend
