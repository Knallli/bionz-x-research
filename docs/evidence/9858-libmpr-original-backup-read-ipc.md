# E9858 — Original ILCE-6400 Backup read IPC

2026-12-11. The original ILCE-6400 `libbackup.so` read path executes through the original userspace UIPC wrapper, stock kernel ioctl dispatcher, original `backup.ko` queue callback and original package-preset lookup. The key `0x003c038c` observed at both original legacy MP4 factory boundaries now has a positive end-to-end read contract. The exact adjacent key `0x003c036c` yields a different independently expected byte. The absent key `0x003cffff` yields `0xffffffff` and preserves the entire output buffer and its guards. Both linked layouts matched the same outcomes in forward and reverse order, with the original pool recycling the returned block.

## Identities and original initialization

The existing E9809 linked userspace sets are loaded with provider bases `0x10000000` and `0x14000000`. The exact original `libbackup.so` SHA-256 is `ab3ad7b492a1654bfa3f1468106785f933539fffcbe709f808af8dc2c59bbc15`. The exact original `backup.ko` SHA-256 is `63c69e991a8da77e301a7090c8ba6e4dcced43921e88415e3591cf0e96dbb2c6`. The packaged `0110_backup/SYSASTRA-DSLR/DX2/CX62600_UC2.bin` preset SHA-256 is `241c8521035bc9ff1edbe66cf3d42d81879a4bef8ff9e21cbfb84530a1446154`. The E9809 stock kernel and UIPC module are reused with their existing pins.

The fixture presents the checked package preset as a read-only guest mapping. The original `backup_init` executes through the original lock loop, initializing all 256 `__rt_mutex_init` and `__rt_rwsem_init` pairs, and stops at original `.init.text+0x5c` before device registration. Original `Data_init` then validates the supplied preset and returns zero. The initial sync registration in original `backup_osal_init` at `.text+0x50c8` executes the real `osal_reg_sync_msg_queue_cb` for queue `0x003e014d` and returns zero at `.text+0x50ec`. This registers original `func_cb_sync` at `.text+0x4f6c`. The separate async queue and full Linux boot path are outside this fixture.

## Read and recycle

| Original handoff | Verified observation |
| --- | --- |
| `libbackup.so+0x1204` to `osal_valloc_msg_wait` | Ioctl `0x8000000a` allocates an original 64-byte message with flags `1` for queue `0x003e014d`. |
| `osal_snd_sync_msg` to kernel `__k_4u_snd_sync_msg` | Ioctl `0x80000005` sends original opcode `3`, subcount `2`, the exact key and the declared guarded user output. |
| Kernel `func_cb_sync` → `backup_osal_call_func` → `Backup_read` | Original `.text+0x53a4` passes the key and output to `Backup_read` at `.text+0xec8`. The original module takes the subsystem read lock and runs `Data_SearchId`. Present descriptors run the original size, data-pointer and guarded copy paths. |
| Original reply and `osal_free_msg` | Reply word `+4` carries the original size or negative result. Ioctl `0x8000000b` releases the exact allocation through `vpool_free`; the next read uses the same block. |

The caller result and all guarded output bytes are compared with an independent BK4 descriptor oracle, using the original read-only package. The two positive keys each return `1`. Their output SHA-256 values are `4bf5122f344554c53bde2ebb8cd2b7e3d1600ad631c385a5d7cce23c7785459a` and `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`. The absent descriptor returns `0xffffffff` and has zero output bytes. Each original ioctl itself returns zero for all three request cases, so the protocol's negative result comes from the original in-message result word. The construct allocates, sends and frees each message in one original lifetime. It admits only the pinned queue and operation shapes with declared userspace pointers and exact stock ioctl dispatch. No host files, devices or synthesized replies are consulted after the fixture starts.

This is a stock read-only package-preset contract for the demonstrated original keys and their exact transport. Persistent setting files, additional keys, other queue operations, and independent legacy class media read/write ownership remain open. No libmpr function or ABI grade is proposed by this evidence.

## Verification

```sh
python -m tools.research.libmpr_original_backup verify
python -m tools.research.libmpr_original_backup verify --reverse
python -m tools.research.libmpr_original_logger verify
```

The verifier uses the extracted E2749 userspace tree, stock E9809 kernel inputs and checked package preset, with an explicit `--preset` path available for a relocated package. The [pinned receipt](../libmpr-map/original-backup-read-contract.jsonl) SHA-256 is `1d4e9149bdf7cc6b3af2bd74e7dd2d90fe4489d82cb9ecf98e1c8c5f6049c8ba`. The earlier lower-provider and factory boundary receipts are retained under `artifacts/analysis/libmpr-goal80/e9851/backup/`.
