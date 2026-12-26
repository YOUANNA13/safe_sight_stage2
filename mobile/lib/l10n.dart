import 'package:flutter/material.dart';
import 'package:intl/intl.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'models.dart';

/// Language and theme, remembered on the device.
class AppSettings extends ChangeNotifier {
  AppSettings._();
  static final instance = AppSettings._();

  String language = 'en';
  ThemeMode themeMode = ThemeMode.system;
  bool get isArabic => language == 'ar';

  Future<void> load() async {
    DateFormat.useNativeDigitsByDefaultFor('ar', false); // 0-9, as on the website
    final prefs = await SharedPreferences.getInstance();
    final device = WidgetsBinding.instance.platformDispatcher.locale.languageCode;
    language = prefs.getString('language') ?? (device == 'ar' ? 'ar' : 'en');
    themeMode = ThemeMode.values.asNameMap()[prefs.getString('theme')] ?? ThemeMode.system;
  }

  Future<void> toggleLanguage() async {
    language = isArabic ? 'en' : 'ar';
    notifyListeners();
    // Texts come from tr(), which const widgets don't listen to: rebuild everything that is open.
    void rebuild(Element e) {
      e.markNeedsBuild();
      e.visitChildren(rebuild);
    }

    WidgetsBinding.instance.rootElement?.visitChildren(rebuild);
    await (await SharedPreferences.getInstance()).setString('language', language);
  }

  Future<void> setDark(bool dark) async {
    themeMode = dark ? ThemeMode.dark : ThemeMode.light;
    notifyListeners();
    await (await SharedPreferences.getInstance()).setString('theme', themeMode.name);
  }
}

/// The text in the chosen language. The key is the English text, or a code from the server such as `no_helmet`.
/// Names a company typed itself stay as they are.
String tr(String key) => (AppSettings.instance.isArabic ? arabic[key] : null) ?? codes[key] ?? key;

String _format(String Function(String locale) f) => f(AppSettings.instance.language);
String formatTime(DateTime t) => _format((l) => DateFormat('h:mm:ss a', l).format(t));
String formatDate(DateTime t) => _format((l) => DateFormat('EEEE, d MMMM y', l).format(t));
String formatWeekday(DateTime t) => _format((l) => DateFormat('E', l).format(t));

String formatWhen(DateTime t) {
  final now = DateTime.now();
  final days = DateTime(now.year, now.month, now.day).difference(DateTime(t.year, t.month, t.day)).inHours ~/ 24;
  final time = _format((l) => DateFormat('h:mm a', l).format(t));
  if (days == 0) return '${tr('Today')} $time';
  if (days == 1) return '${tr('Yesterday')} $time';
  return '${_format((l) => DateFormat('d MMM', l).format(t))} $time';
}

/// The server writes "Worker #1025: Detected without a safety helmet. Main gate · Excavation edge".
String notificationText(AppNotification n) {
  if (!AppSettings.instance.isArabic) return n.body;
  var text = n.body.replaceFirst('Worker #', 'العامل رقم ');
  for (final phrase in serverPhrases) {
    text = text.replaceFirst(phrase, arabic[phrase]!);
  }
  return text;
}

const serverPhrases = [
  'Detected without a safety helmet and reflective vest',
  'Detected without a safety helmet',
  'Detected without a reflective vest',
  'Entered a restricted area',
  'Entered a dangerous area',
  'The safety chain was left open',
];

/// English texts for the server's codes.
const codes = {
  'no_helmet': 'Missing safety helmet',
  'no_vest': 'Missing reflective vest',
  'no_helmet_no_vest': 'Missing helmet and vest',
  'restricted_zone': 'Restricted area entry',
  'danger_zone': 'Dangerous area entry',
  'chain_open': 'Safety chain open',
  'helmet': 'Safety helmet',
  'vest': 'Reflective vest',
  'boots': 'Safety boots',
  'gloves': 'Protective gloves',
  'insulated_gloves': 'Insulated gloves',
  'welding_helmet': 'Welding helmet',
  'protective_clothing': 'Protective clothing',
  'goggles': 'Safety goggles',
  'ear_protection': 'Ear protection',
  'mixer_truck': 'Mixer trucks',
  'vehicle_other': 'Other vehicles',
  'wheelbarrow': 'Wheelbarrows',
  'status_new': 'New',
  'status_acknowledged': 'Acknowledged',
  'status_investigating': 'Under investigation',
  'status_resolved': 'Resolved',
  'severity_high': 'High risk',
  'severity_medium': 'Medium risk',
  'source_ai': 'AI detection',
  'source_manual': 'Image check',
  'source_demo': 'Demo (simulated)',
  'zone_restricted': 'Restricted area',
  'zone_machinery': 'Dangerous machinery',
  'zone_electrical': 'Electrical room',
  'zone_authorized_only': 'Authorised people only',
  'zone_special_ppe': 'Special equipment required',
  'role_project_manager': 'Project Manager',
  'role_hse': 'HSE Officer',
  'role_site_engineer': 'Site Engineer',
  'role_hr_manager': 'HR Manager',
};

const arabic = {
  // signing in
  'See risks. Ensure safety.': 'اكتشف المخاطر. اضمن السلامة.',
  'Manager': 'مدير',
  'Worker': 'عامل',
  'Company code': 'رمز الشركة',
  'Welcome': 'أهلًا بك',
  'Choose how you want to sign in': 'اختر طريقة تسجيل الدخول',
  'Manager login': 'دخول المدير',
  'Worker login': 'دخول العامل',
  'Monitor alerts, cameras and workers': 'متابعة التنبيهات والكاميرات والعمال',
  'See your safety status and violations': 'عرض حالة سلامتك ومخالفاتك',
  'Choose your company': 'اختر شركتك',
  'The company list could not be loaded': 'تعذر تحميل قائمة الشركات',
  'Loading companies...': 'جارٍ تحميل الشركات...',
  'Other company (enter its code)': 'شركة أخرى (أدخل رمزها)',
  'Employee ID': 'الرقم الوظيفي',
  'Email or username': 'البريد الإلكتروني أو اسم المستخدم',
  'Password': 'كلمة السر',
  'Show password': 'إظهار كلمة السر',
  'Hide password': 'إخفاء كلمة السر',
  'Required': 'هذا الحقل مطلوب',
  'Sign in': 'تسجيل الدخول',
  'Signing in...': 'جارٍ تسجيل الدخول...',
  'Sign out': 'تسجيل الخروج',
  'Forgot your password? Your manager can give you a temporary one.':
      'نسيت كلمة السر؟ يمكن لمديرك إعطاؤك كلمة سر مؤقتة.',
  'Server address': 'عنوان الخادم',
  'Save and test': 'حفظ واختبار',
  'Connected to the server': 'تم الاتصال بالخادم',
  'Dark mode': 'الوضع الداكن',
  'Language': 'اللغة',
  'Choose your own password': 'اختر كلمة سر خاصة بك',
  'Change password': 'تغيير كلمة السر',
  'You signed in with a temporary password. Choose a new one to continue.':
      'سجّلت الدخول بكلمة سر مؤقتة. اختر كلمة جديدة للمتابعة.',
  'Temporary password': 'كلمة سر مؤقتة',
  'Current password': 'كلمة السر الحالية',
  'New password': 'كلمة السر الجديدة',
  'Repeat the password': 'أعد كتابة كلمة السر',
  'Use at least 8 characters with a letter and a number': 'استخدم 8 أحرف على الأقل مع حرف ورقم',
  "The passwords don't match": 'كلمتا السر غير متطابقتين',
  'Save password': 'حفظ كلمة السر',
  'Your password was changed': 'تم تغيير كلمة السر',
  // errors
  'Sign-in failed. Check the company, your details and the password.':
      'تعذر تسجيل الدخول. راجع الشركة وبياناتك وكلمة السر.',
  'This account is turned off. Ask your manager.': 'هذا الحساب متوقف. راجع مديرك.',
  'Your session has expired. Please sign in again.': 'انتهت الجلسة. سجّل الدخول مرة أخرى.',
  'Too many attempts. Wait 5 minutes and try again.': 'محاولات كثيرة. انتظر 5 دقائق ثم حاول مرة أخرى.',
  'Your account is not allowed to do this': 'حسابك غير مصرح له بذلك',
  'This is no longer available': 'هذا العنصر لم يعد متاحًا',
  'The server has a problem. Try again later.': 'توجد مشكلة في الخادم. حاول لاحقًا.',
  'The server did not answer. Try again in a minute.': 'الخادم لا يستجيب. حاول بعد دقيقة.',
  'No connection to the server': 'لا يوجد اتصال بالخادم',
  'Check the values you entered': 'راجع القيم التي أدخلتها',
  'This address is not valid': 'هذا العنوان غير صالح',
  'The current password is wrong': 'كلمة السر الحالية غير صحيحة',
  'Choose a different password': 'اختر كلمة سر مختلفة',
  'The password must not be your ID, name or email': 'يجب ألا تكون كلمة السر رقمك أو اسمك أو بريدك',
  'This employee ID already exists': 'هذا الرقم الوظيفي موجود بالفعل',
  'This job role already exists': 'هذه الوظيفة موجودة بالفعل',
  'Retry': 'إعادة المحاولة',
  // navigation and common words
  'Home': 'الرئيسية',
  'Alerts': 'التنبيهات',
  'Cameras': 'الكاميرات',
  'Workers': 'العمال',
  'More': 'المزيد',
  'My safety': 'سلامتي',
  'My violations': 'مخالفاتي',
  'Profile': 'ملفي',
  'Notifications': 'الإشعارات',
  'View': 'عرض',
  'View all': 'عرض الكل',
  'Show more': 'عرض المزيد',
  'All': 'الكل',
  'Today': 'اليوم',
  'Yesterday': 'أمس',
  'Cancel': 'إلغاء',
  'Save': 'حفظ',
  'Done': 'تم',
  'Add': 'إضافة',
  'Edit': 'تعديل',
  'Change': 'تغيير',
  'Choose': 'اختيار',
  'Clear': 'مسح',
  'Apply': 'تطبيق',
  'Continue': 'متابعة',
  'open': 'مفتوحة',
  // demo data
  'DEMO': 'تجريبي',
  'Demo company: its people and the events marked DEMO are simulated.':
      'شركة تجريبية: الأشخاص والأحداث المعلَّمة «تجريبي» للمحاكاة فقط.',
  'Simulated event with a drawn picture. It is not a real camera detection.':
      'حدث محاكاة بصورة مرسومة، وليس رصدًا حقيقيًا من كاميرا.',
  'Run a demo scenario': 'تشغيل سيناريو تجريبي',
  'Creates a simulated event, marked DEMO': 'ينشئ حدث محاكاة عليه علامة «تجريبي»',
  'These events are simulated. No camera or AI is used, the picture is a drawing, and everything stays marked DEMO.':
      'هذه الأحداث محاكاة. لا تُستخدم كاميرا أو ذكاء اصطناعي، والصورة رسم، ويبقى كل شيء معلَّمًا «تجريبي».',
  'Nobody chosen: the alert will say the worker is not identified.':
      'لم يُختر أحد: سيظهر في التنبيه أن العامل غير محدد.',
  // worker
  'No open violations': 'لا توجد مخالفات مفتوحة',
  'Needs your attention': 'يحتاج إلى انتباهك',
  'Keep wearing your safety equipment.': 'استمر في ارتداء معدات السلامة.',
  'Open violations': 'المخالفات المفتوحة',
  'Recent violations': 'أحدث المخالفات',
  'No violations on your record': 'لا توجد مخالفات في سجلك',
  'Required safety equipment': 'معدات السلامة المطلوبة',
  'No equipment is set for this job yet.': 'لم تُحدد معدات لهذه الوظيفة بعد.',
  'Reported missing': 'مسجَّل كناقص',
  'No open violation': 'لا مخالفة مفتوحة',
  'Not checked by AI': 'لا يفحصه الذكاء الاصطناعي',
  'The cameras detect missing helmets and vests but cannot recognise people, so worn equipment is not confirmed here.':
      'تكتشف الكاميرات غياب الخوذة والسترة لكنها لا تتعرف على الأشخاص، لذلك لا يؤكَّد هنا ارتداء المعدات.',
  'My job': 'وظيفتي',
  'Full name': 'الاسم الكامل',
  'Company': 'الشركة',
  'Department': 'القسم',
  'Job title': 'المسمى الوظيفي',
  'Work location': 'موقع العمل',
  'Violations on record': 'المخالفات المسجلة',
  'Violation details': 'تفاصيل المخالفة',
  // alerts
  'Alert details': 'تفاصيل التنبيه',
  'Evidence image': 'صورة الإثبات',
  'No picture was saved for this event': 'لم تُحفظ صورة لهذا الحدث',
  'Tap the picture to zoom': 'اضغط على الصورة للتكبير',
  'Date': 'التاريخ',
  'Time': 'الوقت',
  'Camera': 'الكاميرا',
  'Location': 'الموقع',
  'Safety zone': 'منطقة السلامة',
  'AI confidence': 'ثقة الذكاء الاصطناعي',
  'Status': 'الحالة',
  'Source': 'المصدر',
  'Updated by': 'آخر تحديث بواسطة',
  'Note': 'ملاحظة',
  'Identify': 'تحديد',
  'Worker name': 'اسم العامل',
  'Worker ID': 'رقم العامل',
  'Worker not identified': 'لم يتم تحديد العامل',
  'The cameras cannot recognise people. Look at the picture and choose who it is.':
      'الكاميرات لا تتعرف على الأشخاص. انظر إلى الصورة واختر العامل.',
  'Who is in the picture?': 'من في الصورة؟',
  'Search by name or ID': 'ابحث بالاسم أو الرقم',
  'Remove worker from this violation': 'إزالة العامل من هذه المخالفة',
  'Worker removed from this violation': 'تمت إزالة العامل من هذه المخالفة',
  "Saved in the worker's record and notifications": 'تم الحفظ في سجل العامل وإشعاراته',
  'Filters': 'تصفية',
  'Any date': 'أي تاريخ',
  'From time': 'من الساعة',
  'To time': 'إلى الساعة',
  'Violation type': 'نوع المخالفة',
  'Nothing matches these filters': 'لا توجد نتائج مطابقة',
  // home
  'Site is safe': 'الموقع آمن',
  'New safety alerts': 'تنبيهات سلامة جديدة',
  'Tap to view': 'اضغط للعرض',
  'PPE compliance today': 'الالتزام بالمعدات اليوم',
  'Violations today': 'مخالفات اليوم',
  'Total violations': 'إجمالي المخالفات',
  'Safety zones': 'مناطق السلامة',
  'Recent incidents': 'أحدث الحوادث',
  'No violations': 'لا توجد مخالفات',
  'Violations, last 7 days': 'المخالفات، آخر 7 أيام',
  'Today by type': 'اليوم حسب النوع',
  'Site activity today': 'نشاط الموقع اليوم',
  // workers
  'Add new worker': 'إضافة عامل جديد',
  'Account': 'الحساب',
  'Turned off': 'متوقف',
  'Turn on': 'تشغيل',
  'Turn off': 'إيقاف',
  'Make a new temporary password? The current one will stop working.':
      'إنشاء كلمة سر مؤقتة جديدة؟ ستتوقف الكلمة الحالية عن العمل.',
  'Turn off this account? The person is signed out at once.': 'إيقاف هذا الحساب؟ سيتم تسجيل خروج الشخص فورًا.',
  'Give this password to the person': 'أعطِ كلمة السر هذه للشخص',
  'They will choose their own password the first time they sign in. It will not be shown again.':
      'سيختار كلمة سر خاصة به عند أول دخول. لن تظهر هذه الكلمة مرة أخرى.',
  // cameras
  'Camera ID': 'رقم الكاميرا',
  'Last signal': 'آخر إشارة',
  'Latest events': 'أحدث الأحداث',
  'Open live view': 'فتح البث المباشر',
  'Live': 'مباشر',
  'No signal': 'لا توجد إشارة',
  'Demo camera': 'كاميرا تجريبية',
  'No cameras yet': 'لا توجد كاميرات بعد',
  'Cameras show up here once the system on site starts sending.':
      'تظهر الكاميرات هنا عندما يبدأ نظام الموقع بالإرسال.',
  'Live video. The boxes are drawn by the AI program on site.': 'بث مباشر. المربعات يرسمها برنامج الذكاء الاصطناعي بالموقع.',
  'This is a demo camera with no real video. The picture is from its last simulated event.':
      'كاميرا تجريبية بلا بث حقيقي. الصورة من آخر حدث محاكاة.',
  'No live video right now.': 'لا يوجد بث مباشر الآن.',
  'No live video right now. The picture is from the last event.': 'لا يوجد بث مباشر الآن. الصورة من آخر حدث.',
  // zones and job roles
  'Add zone': 'إضافة منطقة',
  'Edit zone': 'تعديل المنطقة',
  'Zone name': 'اسم المنطقة',
  'Zone is active': 'المنطقة مفعّلة',
  'Type': 'النوع',
  'Safe': 'آمنة',
  'Unsafe': 'غير آمنة',
  'Tap the corners of the zone on the picture': 'اضغط على زوايا المنطقة في الصورة',
  'Enter a name and tap at least 3 corners on the picture': 'أدخل اسمًا وحدد 3 زوايا على الأقل في الصورة',
  'The server raises an alert when the camera tracks a person standing inside a zone. It cannot tell who is authorised, so every entry is reported.':
      'يصدر الخادم تنبيهًا عندما ترصد الكاميرا شخصًا داخل المنطقة. لا يمكنه معرفة المصرح لهم، لذلك يُسجَّل كل دخول.',
  'Job roles and equipment': 'الوظائف والمعدات',
  'Add job role': 'إضافة وظيفة',
  // notifications
  'Mark all read': 'تحديد الكل كمقروء',
  'Unread': 'غير مقروء',
  'PPE': 'المعدات',
  'Zones': 'المناطق',
  'Barriers': 'الحواجز',
  'No notifications yet': 'لا توجد إشعارات بعد',
  'In-app notifications: they arrive while the app is running.': 'إشعارات داخل التطبيق: تصل أثناء تشغيل التطبيق فقط.',
  'Safety alerts': 'تنبيهات السلامة',
  'PPE violation': 'مخالفة معدات السلامة',
  'Critical safety alert': 'تنبيه سلامة خطير',
  'A safety violation has been recorded on your account': 'تم تسجيل مخالفة سلامة على حسابك',
  'Detected without a safety helmet and reflective vest': 'رُصد بدون خوذة وسترة عاكسة',
  'Detected without a safety helmet': 'رُصد بدون خوذة سلامة',
  'Detected without a reflective vest': 'رُصد بدون سترة عاكسة',
  'Entered a restricted area': 'دخول منطقة محظورة',
  'Entered a dangerous area': 'دخول منطقة خطرة',
  'The safety chain was left open': 'تُركت سلسلة الأمان مفتوحة',
  // codes
  'no_helmet': 'بدون خوذة سلامة',
  'no_vest': 'بدون سترة عاكسة',
  'no_helmet_no_vest': 'بدون خوذة وسترة',
  'restricted_zone': 'دخول منطقة محظورة',
  'danger_zone': 'دخول منطقة خطرة',
  'chain_open': 'سلسلة الأمان مفتوحة',
  'helmet': 'خوذة سلامة',
  'vest': 'سترة عاكسة',
  'boots': 'حذاء سلامة',
  'gloves': 'قفازات واقية',
  'insulated_gloves': 'قفازات عازلة',
  'welding_helmet': 'خوذة لحام',
  'protective_clothing': 'ملابس واقية',
  'goggles': 'نظارات واقية',
  'ear_protection': 'واقي أذن',
  'mixer_truck': 'خلاطات أسمنت',
  'vehicle_other': 'مركبات أخرى',
  'wheelbarrow': 'عربات يد',
  'status_new': 'جديد',
  'status_acknowledged': 'تم الاستلام',
  'status_investigating': 'قيد التحقيق',
  'status_resolved': 'تم الحل',
  'severity_high': 'خطورة عالية',
  'severity_medium': 'خطورة متوسطة',
  'source_ai': 'رصد بالذكاء الاصطناعي',
  'source_manual': 'فحص صورة',
  'source_demo': 'تجريبي (محاكاة)',
  'zone_restricted': 'منطقة محظورة',
  'zone_machinery': 'آلات خطرة',
  'zone_electrical': 'غرفة كهرباء',
  'zone_authorized_only': 'للمصرح لهم فقط',
  'zone_special_ppe': 'تتطلب معدات خاصة',
  'role_project_manager': 'مدير المشروع',
  'role_hse': 'مسؤول السلامة',
  'role_site_engineer': 'مهندس الموقع',
  'role_hr_manager': 'مدير الموارد البشرية',
  // job titles and departments of the demo companies
  'Construction Worker': 'عامل بناء',
  'Electrician': 'كهربائي',
  'Crane Operator': 'مشغل رافعة',
  'Welding Worker': 'عامل لحام',
  'Machine Operator': 'مشغل آلات',
  'General Factory Worker': 'عامل مصنع',
  'Site Operations': 'عمليات الموقع',
  'Electrical': 'الكهرباء',
  'Heavy Equipment': 'المعدات الثقيلة',
  'Welding': 'اللحام',
  'Production': 'الإنتاج',
  'Maintenance': 'الصيانة',
};
