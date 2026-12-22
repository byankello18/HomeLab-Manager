#!/bin/sh
# Used by the API when adding a VM: ssh calls this to get the password you
# typed into the dashboard. The password only exists in the environment of
# that one ssh process; it is never written to disk.
printf '%s\n' "$HOMELABMGR_SSH_PW"
