## Summary

Removed the line that collects connector Python files from the backup script.

## Change

- **File:** `root/sbin/dunrobin-backup`
- **Removed:** The `grab` command that collected `$C/server.py $C/auth.py $C/add_icloud.py $C/setup_secrets.py $C/requirements.txt`

This line was mistakenly included in a previous update. These connector files should not be part of the snapshot backup.

## Verification

- `bash -n root/sbin/dunrobin-backup` passes cleanly (syntax check OK)

## Testing

- Script syntax validated with `bash -n`
