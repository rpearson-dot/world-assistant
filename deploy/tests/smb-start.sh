#!/bin/sh
# Starts the test Samba share (user hauser, password hapass: a throwaway, for the test share only).
set -eu
(echo hapass; echo hapass) | smbpasswd -c /etc/samba/smb-test.conf -s -a hauser
exec smbd -F --no-process-group -s /etc/samba/smb-test.conf
