# Maintainer: Helwan Linux
pkgname=nema-start
pkgver=1.2.1
pkgrel=1
pkgdesc="Nema Start: the application menu of Nema Desktop (search, favorites, calculator, power buttons)"
arch=('any')
url="https://github.com/nema-desktop"
license=('GPL3')
depends=('python' 'python-gobject' 'gtk3' 'librsvg')
optdepends=(
    'i3lock: screen lock button'
    'polkit-gnome: lets the restart/shut down/suspend buttons ask for permission when the session needs it'
    'nema-session: the Logout button uses "nema-session -y logout" (closes applications cleanly)'
    'nema-panel: taskbar whose Nema button opens Nema Start'
)
makedepends=('make')

package() {
    cd "$startdir"
    make DESTDIR="$pkgdir" PREFIX=/usr install
}
