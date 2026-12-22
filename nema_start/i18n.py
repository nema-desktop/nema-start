"""English and Arabic texts."""
import os

TEXT = {  # key: (English, Arabic)
    "title": ("Nema Start", "Nema Start"),
    "search": ("Search apps, or type a command or a sum",
               "ابحث في التطبيقات، أو اكتب أمراً أو عملية حسابية"),
    "fav": ("Favorites", "المفضلة"),
    "recent": ("Recent", "الأخيرة"),
    "all": ("All apps", "كل التطبيقات"),
    "Multimedia": ("Multimedia", "الوسائط"),
    "Development": ("Development", "البرمجة"),
    "Education": ("Education", "التعليم"),
    "Games": ("Games", "الألعاب"),
    "Graphics": ("Graphics", "الرسوميات"),
    "Internet": ("Internet", "الإنترنت"),
    "Office": ("Office", "المكتب"),
    "Science": ("Science", "العلوم"),
    "Settings": ("Settings", "الإعدادات"),
    "System": ("System", "النظام"),
    "Utilities": ("Utilities", "الأدوات"),
    "Other": ("Other", "أخرى"),
    "no_fav": ("No favorites yet\nRight-click an app to add it",
               "لا توجد مفضلة بعد\nاضغط بزر الفأرة الأيمن على تطبيق لإضافته"),
    "no_recent": ("Nothing here yet\nApps you open will appear here",
                  "لا شيء هنا بعد\nالتطبيقات التي تفتحها ستظهر هنا"),
    "run": ("Run: ", "تشغيل: "),
    "copy": ("Press Enter to copy the result", "اضغط Enter لنسخ النتيجة"),
    "admin": ("Run as administrator", "تشغيل كمسؤول"),
    "add_fav": ("Add to favorites", "إضافة إلى المفضلة"),
    "del_fav": ("Remove from favorites", "إزالة من المفضلة"),
    "lock": ("Lock", "قفل الشاشة"),
    "logout": ("Log out", "تسجيل الخروج"),
    "suspend": ("Suspend", "سكون"),
    "reboot": ("Restart", "إعادة التشغيل"),
    "poweroff": ("Shut down", "إيقاف التشغيل"),
    "cancel": ("Cancel", "إلغاء"),
    "power_failed": ("Could not run: %s", "تعذّر التنفيذ: %s"),
}


def is_arabic(env=None):
    env = os.environ if env is None else env
    lang = env.get("LC_ALL") or env.get("LC_MESSAGES") or env.get("LANG") or ""
    return lang.startswith("ar")


def make_tr(arabic):
    index = 1 if arabic else 0

    def tr(key):
        entry = TEXT.get(key)
        return entry[index] if entry else key
    return tr
