# Nema Start: installs under DESTDIR/PREFIX.   sudo make install
PREFIX  ?= /usr
DESTDIR ?=
SYSCONFDIR ?= /etc
LIB     = $(DESTDIR)$(PREFIX)/lib/nema-start
SHARE   = $(DESTDIR)$(PREFIX)/share

install:
	install -Dm755 bin/nema-start $(DESTDIR)$(PREFIX)/bin/nema-start
	install -d $(LIB)/nema_start
	install -m644 nema_start/*.py $(LIB)/nema_start/
	install -Dm644 assets/nema.svg $(SHARE)/nema-start/nema.svg
	install -Dm644 assets/nema-56.png $(SHARE)/nema-start/nema-56.png
	install -Dm644 assets/nema.svg $(SHARE)/icons/hicolor/scalable/apps/nema-start.svg
	install -Dm644 data/nema-start.desktop $(SHARE)/applications/nema-start.desktop
	# Component: the Nema session keeps it in memory (instant opening) and restarts it if it dies
	install -Dm644 data/nema-start-autostart.desktop $(DESTDIR)$(SYSCONFDIR)/xdg/autostart/nema-start.desktop
	install -Dm644 README.md $(SHARE)/doc/nema-start/README.md
	install -Dm644 CHANGELOG.md $(SHARE)/doc/nema-start/CHANGELOG.md

test:
	python3 -m unittest discover -s tests -v
	./tests/integration.sh

.PHONY: install test
