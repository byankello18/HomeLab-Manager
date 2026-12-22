#!/bin/bash
echo "Upgrading HomeLab VM Dashboard 0.14.0 -> 0.14.1"
for i in $(seq 1 30); do echo "==> step $i of 30"; sleep 0.35; done
echo 0.14.1 > /tmp/t/up/installed_VERSION
echo "HomeLab VM Dashboard 0.14.1 is installed."
