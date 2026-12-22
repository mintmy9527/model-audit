#!/bin/sh
set -eu
exec bash "$(dirname -- "$0")/install.sh" init
