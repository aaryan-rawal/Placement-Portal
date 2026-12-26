# Data retention, backups and uploads

## Retention rules
| Data | Kept for | Setting |
| --- | --- | --- |
| Accounts whose email was never confirmed | 7 days | KEEP_UNVERIFIED_DAYS |
| Read notifications | 90 days | KEEP_NOTIFICATION_DAYS |
| Audit entries | 730 days | KEEP_AUDIT_DAYS |
| Device addresses and legacy gate failure records | 30 days | KEEP_GATE_DAYS |
| Live and saved résumés (with extracted text) and photos of graduates | 1 full year after the graduation year | KEEP_GRADUATED_YEARS |
| Backups | 30 days (the newest is always kept) | `flask backup --keep-days` |

Profiles, applications and placement outcomes stay until an administrator deletes the account.
Deleted data remains inside older backups until they expire. These periods are starting points;
the placement office should agree them against college policy and the law that applies.

`flask --app app retention` shows what would be removed. Add `--apply` to delete.

## Backups
    flask --app app backup --dir backups
    flask --app app verify-backup --dir backups

`verify-backup` checks the checksum, restores into a throwaway database and confirms every table
can be read. For PostgreSQL set VERIFY_DATABASE_URL to an **empty** scratch database; it is wiped
after the check, and a database that already has tables is refused.

Backups hold personal data. Set BACKUP_KEY, copy them off the server, and keep the key separately.

### Restoring for real
Stop web and worker first. For an encrypted file, decrypt it:

    python -c "import os,sys; from cryptography.fernet import Fernet; sys.stdout.buffer.write(Fernet(os.environ['BACKUP_KEY']).decrypt(open(sys.argv[1],'rb').read()))" FILE.enc > restore.dump

PostgreSQL, into a new empty database: `pg_restore --no-owner --exit-on-error -d NEWDB restore.dump`,
then point DATABASE_URL at it. SQLite: replace `instance/portal.db` with the decrypted file.

## Upload scanning
With CLAMD_HOST set, each photo and résumé is scanned before it is parsed or stored. If the scanner
cannot give a verdict the upload is refused (503). 
For files stored earlier, or to re-check them against newer signatures:

    flask --app app rescan          # report only
    flask --app app rescan --apply  # remove infected files and notify the owners

## Portal device addresses

The `gate_ip` table keeps the IP addresses used by admin and company portal devices, and flags those of blocked devices. It is not shown in the app and is not deleted automatically. Restrict database access to the IT team.
