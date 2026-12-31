.DEFAULT_GOAL := help
.PHONY: help setup install test preview scan status logs disable

help:
	@echo "make test            Run isolated tests"
	@echo "sudo make preview    Preview cleanup using checkout defaults"
	@echo "sudo make scan       Report Kontiner volumes and sizes"
	@echo "sudo make setup      Install and enable automatic cleanup"
	@echo "sudo make install    Install files only, preserving configuration"
	@echo "make status          Show timer schedule and enabled state"
	@echo "sudo make logs       Show recent cleanup logs"
	@echo "sudo make disable    Stop and disable the timer"

test:
	/usr/bin/python3 -B -m unittest -b

preview:
	/usr/bin/python3 disk_guard.py

scan:
	/usr/bin/python3 disk_guard.py --scan-kontiner

install:
	install -Dm755 disk_guard.py "$(DESTDIR)/usr/local/sbin/disk-guard"
	install -Dm644 -t "$(DESTDIR)/etc/systemd/system" disk-guard.service disk-guard.timer
	test -e "$(DESTDIR)/etc/disk-guard.conf" || install -Dm644 disk-guard.conf "$(DESTDIR)/etc/disk-guard.conf"

setup: test install
ifneq ($(strip $(DESTDIR)),)
	@echo "Staged installation only. Host systemd unchanged."
else
	systemctl daemon-reload
	systemctl enable --now disk-guard.timer
	systemctl is-active disk-guard.timer
	$(MAKE) status
endif

status:
	systemctl list-timers --all --no-pager disk-guard.timer
	systemctl is-enabled disk-guard.timer

logs:
	journalctl -u disk-guard.service -n 50 --no-pager

disable:
	systemctl disable --now disk-guard.timer

.PHONY: package test-install
package:
	./scripts/package.sh "$(VERSION)"

test-install:
	./scripts/package.sh v0.1.0
	./scripts/test-install.sh
