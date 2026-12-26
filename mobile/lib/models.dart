/// Data classes that mirror the platform's JSON.
typedef Json = Map<String, dynamic>;

class Account {
  final int id;
  final String kind; // user | worker
  final String name;
  final String role;
  final String login; // email or employee ID
  final List<String> permissions;
  final bool mustChangePassword;
  final String companyName;
  final bool companyIsDemo;

  Account.fromJson(Json j)
      : id = j['id'] as int,
        kind = j['kind'] as String,
        name = j['name'] as String,
        role = j['role'] as String,
        login = (j['email'] ?? j['employee_id']) as String,
        permissions = (j['permissions'] as List).cast<String>(),
        mustChangePassword = j['must_change_password'] as bool,
        companyName = (j['company'] as Json)['name'] as String,
        companyIsDemo = (j['company'] as Json)['is_demo'] as bool;

  bool get isWorker => kind == 'worker';

  /// Only decides what is shown. The server checks every request again.
  bool can(String permission) => permissions.contains(permission);
}

class Alert {
  final String id;
  final String violation;
  final String severity;
  final String cameraId;
  final String cameraName;
  final String? location;
  final String? department;
  final String? zone;
  final double? confidence;
  final String? snapshotUrl;
  final String status; // new | acknowledged | investigating | resolved
  final String? statusBy;
  final DateTime? statusAt;
  final String? note;
  final String source; // ai | manual | demo
  final DateTime at;
  final bool ongoing;
  final int? workerId;
  final String? workerName;
  final String? employeeId;

  Alert.fromJson(Json j)
      : id = j['alert_id'] as String,
        violation = j['violation'] as String,
        severity = j['severity'] as String,
        cameraId = j['camera_id'] as String,
        cameraName = j['camera_name'] as String,
        location = j['location'] as String?,
        department = j['department'] as String?,
        zone = j['zone'] as String?,
        confidence = (j['confidence'] as num?)?.toDouble(),
        snapshotUrl = j['snapshot_url'] as String?,
        status = j['status'] as String,
        statusBy = j['status_by'] as String?,
        statusAt = parseTime(j['status_ts']),
        note = j['note'] as String?,
        source = j['source'] as String,
        at = parseTime(j['ts'])!,
        ongoing = j['end_ts'] == null,
        workerId = (j['worker'] as Json?)?['id'] as int?,
        workerName = (j['worker'] as Json?)?['name'] as String?,
        employeeId = (j['worker'] as Json?)?['employee_id'] as String?;

  bool get simulated => source == 'demo';
}

class Worker {
  final int id;
  final String employeeId;
  final String name;
  final int? departmentId;
  final String? department;
  final int? jobRoleId;
  final String? jobTitle;
  final String? location;
  final int violations;
  final int openViolations;
  final bool disabled;
  final List<PpeItem> ppe;

  Worker.fromJson(Json j)
      : id = j['id'] as int,
        employeeId = j['employee_id'] as String,
        name = j['name'] as String,
        departmentId = j['department_id'] as int?,
        department = j['department'] as String?,
        jobRoleId = j['job_role_id'] as int?,
        jobTitle = j['job_title'] as String?,
        location = j['location'] as String?,
        violations = j['violations'] as int,
        openViolations = j['open_violations'] as int,
        disabled = j['disabled'] as bool,
        ppe = [for (final p in (j['ppe_status'] as List? ?? [])) PpeItem.fromJson(p as Json)];
}

class PpeItem {
  final String item;
  final String status; // missing | clear | not_checked
  PpeItem.fromJson(Json j)
      : item = j['item'] as String,
        status = j['status'] as String;
}

class AppNotification {
  final int id;
  final String category; // ppe | zone | barrier
  final String violation;
  final String title;
  final String body;
  final String? alertId;
  final bool simulated;
  final DateTime at;
  final bool read;

  AppNotification.fromJson(Json j)
      : id = j['id'] as int,
        category = j['category'] as String,
        violation = j['violation'] as String,
        title = j['title'] as String,
        body = j['body'] as String,
        alertId = j['alert_id'] as String?,
        simulated = j['simulated'] as bool,
        at = parseTime(j['created_at'])!,
        read = j['read'] as bool;
}

DateTime? parseTime(Object? value) => value == null ? null : DateTime.parse(value as String).toLocal();
