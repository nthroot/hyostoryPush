#!/usr/bin/python3

from enum import Enum
import os
import sys
import datetime
import time
import mysql.connector
import boto3
import json
import math
import phonenumbers
import traceback


def load_env(env_path=None):
    if env_path is None:
        env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
    if not os.path.exists(env_path):
        return
    with open(env_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, value = line.split('=', 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            os.environ.setdefault(key, value)


load_env()

import slack
import sms

iOS_platform_application_arn = ''
And_platform_application_arn = 'arn:aws:sns:ap-northeast-2:210838148108:app/GCM/hyostory_android'
server_type = ''

conn = None
dbconfig = ''
server_path = ''

AWS_REGION = 'ap-northeast-2'
AWS_ACCESS_KEY_ID = os.environ.get('AWS_ACCESS_KEY_ID', '')
AWS_SECRET_ACCESS_KEY = os.environ.get('AWS_SECRET_ACCESS_KEY', '')


_SNS_CLIENT = boto3.client(
    'sns',
    region_name=AWS_REGION,
    aws_access_key_id=AWS_ACCESS_KEY_ID,
    aws_secret_access_key=AWS_SECRET_ACCESS_KEY,
)


class AlarmPush(Enum):
    none = 0
    start = 1
    startReminder = 2
    startAfter = 3
    end = 4
    endReminder = 5
    endAfter = 6
    more = 7
    allday = 8


class CommentType(Enum):
    none = 0
    alarmCreated = 1
    comment = 2
    photoComment = 3
    alarmIn = 4
    alarmOut = 5
    alarmStartReminder = 6
    alarmStart = 7
    alarmStartConfirm = 8
    alarmEndReminder = 9
    alarmEnd = 10
    alarmEndConfirm = 11
    alarmNotConfirmed = 12
    alarmConfirmed = 13
    alarmOpen = 14
    alarmAllday = 15
    alarmMore = 16
    created = 17
    entered = 18
    left = 19
    kicked = 20
    cancel = 21
    alarmEdit = 22
    cancelRestore = 23
    complete = 24
    completeRestore = 25
    tagOn = 26
    tagOff = 27
    invited = 28
    sharing = 29
    sharing_cancel = 30
    restore = 31


def _sns_arn_table():
    return '`hyostory.live`.aws_sns_arn'


def execute(query, param=None, dictionary=None):
    global conn
    try:
        cursor = conn.cursor(buffered=True, dictionary=dictionary)
        cursor.execute(query, param)
    except (AttributeError, mysql.connector.errors.OperationalError):
        conn = mysql.connector.connect(**dbconfig)
        cursor = conn.cursor(buffered=True, dictionary=dictionary)
        cursor.execute("SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED;")
        cursor.execute(query, param)
    except mysql.connector.errors.InternalError as e:
        print(e)
    return cursor


def commit():
    global conn
    if conn is not None:
        conn.commit()


def rollback():
    global conn
    if conn is not None:
        try:
            conn.rollback()
        except Exception:
            pass


def access_log(data):
    log_dir = os.path.join(server_path, 'log')
    os.makedirs(log_dir, exist_ok=True)
    with open(os.path.join(log_dir, 'access.log'), 'a', encoding='utf-8') as f:
        f.write(
            f"[{time.ctime(time.time())}] [{data['platform']}] [{data['device_token']}] "
            f"{data['finish_time']} {data['result']}\n"
        )


def error_log(error_msg, device_token=''):
    log_dir = os.path.join(server_path, 'log')
    os.makedirs(log_dir, exist_ok=True)
    with open(os.path.join(log_dir, 'error.log'), 'a', encoding='utf-8') as f:
        f.write(f"[{time.ctime(time.time())}] {error_msg} ({device_token})\n")


def convert_phone_number(phone, format_option):
    if not phone:
        return ''
    phone1 = phonenumbers.parse(phone, 'KR')
    if format_option == 'NATIONAL':
        return phonenumbers.format_number(phone1, phonenumbers.PhoneNumberFormat.NATIONAL)
    if format_option == 'INTERNATIONAL':
        return phonenumbers.format_number(phone1, phonenumbers.PhoneNumberFormat.INTERNATIONAL)
    if format_option == 'E164':
        return phonenumbers.format_number(phone1, phonenumbers.PhoneNumberFormat.E164)
    return phone


def create_platform_endpoint(arn, token):
    try:
        resp = _SNS_CLIENT.create_platform_endpoint(
            PlatformApplicationArn=arn,
            Token=token,
            CustomUserData='',
            Attributes={
                'Enabled': 'true',
                'Token': token,
            },
        )
        return resp['EndpointArn']
    except Exception as e:
        msg = str(e)
        if 'already exists with the same Token, but different attributes' in msg and 'Endpoint ' in msg:
            return msg.split('Endpoint ')[1].split(' ')[0]
        raise


def get_days(index):
    types = ['월', '화', '수', '목', '금', '토', '일']
    return types[index]


def insert_aws_sns_arn(device_token, endpoint_arn):
    try:
        sql = (
            f"INSERT INTO {_sns_arn_table()}(device_token, endpoint_arn) "
            "VALUES(%s, %s) ON DUPLICATE KEY UPDATE endpoint_arn = VALUES(endpoint_arn)"
        )
        execute(sql, (device_token, endpoint_arn))
        commit()
        return 0
    except Exception:
        rollback()
        return -1


def update_aws_sns_arn(device_token):
    try:
        sql = f"UPDATE {_sns_arn_table()} SET publish = publish + 1 WHERE device_token = %s"
        execute(sql, (device_token,))
        commit()
    except Exception:
        rollback()
        msg = f"{_sns_arn_table()} 테이블 UPDATE 오류가 발생했어요."
        error_log(msg, device_token)
        slack.error(server_type, msg)


def get_reminder_text(data):
    time_reminder = [
        '1분', '5분', '10분', '20분', '30분', '40분', '50분',
        '1시간', '2시간', '3시간', '4시간', '12시간', '24시간'
    ]
    day_reminder = ['오늘', '하루 전', '이틀 전', '사흘 전', '1주일 전', '2주일 전', '한 달 전']
    p_type = AlarmPush(int(data.get('type') or 0))
    push_arg = int(data.get('push_arg') or 0)

    if p_type == AlarmPush.start:
        return f"{data.get('start_time', '').replace('AM', '오전').replace('PM', '오후')} 시작."
    if p_type == AlarmPush.end:
        return f"{data.get('end_time', '').replace('AM', '오전').replace('PM', '오후')} 종료."
    if p_type == AlarmPush.startReminder:
        idx = int(data.get('start_reminder') or 0)
        lbl = time_reminder[idx] if 0 <= idx < len(time_reminder) else ''
        if lbl == '24시간':
            return f"{lbl} 전입니다."
        return f"{data.get('start_time', '').replace('AM', '오전').replace('PM', '오후')} 시작. {lbl} 전입니다."
    if p_type == AlarmPush.endReminder:
        idx = int(data.get('end_reminder') or 0)
        lbl = time_reminder[idx] if 0 <= idx < len(time_reminder) else ''
        if lbl == '24시간':
            return f"종료 {lbl} 전입니다."
        return f"{data.get('end_time', '').replace('AM', '오전').replace('PM', '오후')} 종료. {lbl} 전입니다."
    if p_type == AlarmPush.startAfter:
        idx = int(data.get('start_reminder') or 0)
        lbl = time_reminder[idx] if 0 <= idx < len(time_reminder) else ''
        if lbl == '24시간':
            return f"{lbl} 후입니다."
        return f"{data.get('start_time', '').replace('AM', '오전').replace('PM', '오후')} 시작. {lbl} 후입니다."
    if p_type == AlarmPush.endAfter:
        idx = int(data.get('end_reminder') or 0)
        lbl = time_reminder[idx] if 0 <= idx < len(time_reminder) else ''
        if lbl == '24시간':
            return f"종료 {lbl} 후입니다."
        return f"{data.get('end_time', '').replace('AM', '오전').replace('PM', '오후')} 종료. {lbl} 후입니다."
    if p_type in (AlarmPush.more, AlarmPush.allday):
        d_idx = min(max(int(push_arg / 10), 0), len(day_reminder) - 1)
        return f"{day_reminder[d_idx]}입니다."
    return ''


def insert_comment_history(data, device_token):
    try:
        comment_type = CommentType.none
        p_type = AlarmPush(int(data.get('type') or 0))
        mapping = {
            AlarmPush.more: CommentType.alarmMore,
            AlarmPush.allday: CommentType.alarmAllday,
            AlarmPush.startReminder: CommentType.alarmStartReminder,
            AlarmPush.start: CommentType.alarmStart,
            AlarmPush.startAfter: CommentType.alarmStartConfirm,
            AlarmPush.endReminder: CommentType.alarmEndReminder,
            AlarmPush.end: CommentType.alarmEnd,
            AlarmPush.endAfter: CommentType.alarmEndConfirm,
        }
        comment_type = mapping.get(p_type, CommentType.none)
        execute(
            "INSERT INTO cal_alarm_daily_comment("
            "alarm, alarm_daily, home_user, param, type, created, v_owner, v_share, v_group, v_tag) "
            "VALUES(%s, %s, %s, %s, %s, NOW(), 1, 1, 1, 1)",
            (data['alarm'], data['alarm_daily'], data['home_user'], json.dumps({}), comment_type.value),
        )
        commit()
    except Exception:
        rollback()
        msg = "알림 댓글 추가 중에 오류가 발생했어요."
        error_log(msg, device_token)
        slack.error(server_type, msg)


def _publish_sns_to_user(data, title, body, push_type_val, target_no, sender_hu):
    device_token = data.get('device_token') or ''
    if not device_token:
        return False

    endpoint_arn = data.get('endpoint_arn') or ''
    platform = data.get('platform') or 'iOS'

    if 'Android' in platform:
        create_arn = And_platform_application_arn
        message = {
            'default': 'This is the default message',
            'GCM': json.dumps({
                'priority': 'high',
                'data': {
                    'body': body,
                    'title': title,
                    'type': 'send',
                    'push_type': str(push_type_val),
                    'no': str(target_no),
                    'alarm_daily': str(target_no),
                    'from_user': str(sender_hu),
                },
            }, ensure_ascii=False),
        }
    else:
        create_arn = iOS_platform_application_arn
        aps_payload = json.dumps({
            'aps': {
                'alert': {'body': body, 'title': title},
                'badge': 1,
                'sound': 'default',
                'category': 'send',
                'data': {
                    'body': body,
                    'title': title,
                    'type': 'send',
                    'push_type': int(push_type_val),
                    'no': int(target_no),
                    'alarm_daily': int(target_no),
                    'from_user': int(sender_hu),
                },
            }
        }, ensure_ascii=False)
        message = {
            'default': 'This is the default message',
            'APNS': aps_payload,
            'APNS_SANDBOX': aps_payload,
        }

    if not endpoint_arn:
        endpoint_arn = create_platform_endpoint(create_arn, device_token)
        if not endpoint_arn or insert_aws_sns_arn(device_token, endpoint_arn) == -1:
            msg = f"{_sns_arn_table()} 테이블에 endpoint_arn 저장 오류가 발생했어요."
            error_log(msg, device_token)
            slack.error(server_type, msg)
            return False

    _SNS_CLIENT.publish(
        TargetArn=endpoint_arn,
        Message=json.dumps(message, ensure_ascii=False),
        MessageStructure='json',
    )
    update_aws_sns_arn(device_token)
    return True


def _process_calendar_pushes(today_date, today_time, start_ts):
    data = {}
    slack_data = {'no': ''}
    try:
        rows = execute(
            "SELECT ad.no AS alarm_daily, ad.alarm, a.home_user AS owner_hu, "
            "ap.home_user AS target_hu, ap.type, ap.arg AS push_arg, "
            "DATE_FORMAT(ad.start_time, '%H:%i') AS start_time, "
            "DATE_FORMAT(ad.end_time, '%H:%i') AS end_time, "
            "ad.title, ad.memo, ad.place, ad.start_reminder, ad.end_reminder, "
            "u.no AS user, u.name AS user_name, u.auth, u.platform, u.device_token, "
            "IFNULL(asa.endpoint_arn, '') AS endpoint_arn "
            "FROM cal_alarm_daily_push ap "
            "INNER JOIN cal_alarm_daily ad ON ap.alarm_daily = ad.no "
            "LEFT JOIN cal_alarm a ON ap.alarm = a.no "
            "LEFT JOIN home_user hu ON ap.home_user = hu.no "
            "LEFT JOIN user u ON hu.user = u.no "
            f"LEFT JOIN {_sns_arn_table()} asa ON u.device_token = asa.device_token "
            "WHERE ap.date = %s AND LEFT(ap.time, 5) = %s "
            "AND hu.deactivated = 0 AND u.no IS NOT NULL AND u.auth = 1 "
            "ORDER BY ap.alarm_daily",
            (today_date, today_time),
            dictionary=True,
        ).fetchall() or []

        dup_check_daily = 0
        dup_check_push = 999

        for data in rows:
            reminder_txt = get_reminder_text(data)
            title = f"'{data['title']}' "
            body_parts = []
            if AlarmPush(int(data.get('type') or 0)) == AlarmPush.startReminder:
                if data.get('place'):
                    body_parts.append(f"장소: {data['place'][:15]}")
                if data.get('memo'):
                    body_parts.append(f"메모: {data['memo'][:15]}")
            if reminder_txt:
                body_parts.append(reminder_txt)
            body = '\n'.join(body_parts)

            now_dt = datetime.datetime.now()
            if slack_data['no'] != data['alarm_daily']:
                if slack_data['no'] != '':
                    slack.send(server_type, slack_data)
                slack_data = {
                    'type': 'push',
                    'no': data['alarm_daily'],
                    'time': now_dt.strftime('%H:%M'),
                    'msg': data['title'],
                    'time_str': reminder_txt,
                    'user_names': [],
                }
            slack_data['user_names'].append(data['user_name'])

            try:
                ok = _publish_sns_to_user(
                    data=data,
                    title=title,
                    body=body,
                    push_type_val=1001,
                    target_no=data['alarm_daily'],
                    sender_hu=data.get('owner_hu') or data['target_hu'],
                )
                if ok:
                    access_log({
                        'result': 'OK',
                        'platform': data.get('platform') or 'iOS',
                        'device_token': data.get('device_token') or '',
                        'finish_time': f"{time.time() - start_ts:.4f}s",
                    })
                    if not (dup_check_daily == data['alarm_daily'] and dup_check_push == data['type']):
                        data['home_user'] = data['target_hu']
                        insert_comment_history(data, data.get('device_token') or '')
                    dup_check_daily = data['alarm_daily']
                    dup_check_push = data['type']
            except Exception:
                msg = f"{data.get('user_name')}님이 앱을 삭제하여 푸시를 보낼 수 없습니다."
                error_log(msg, data.get('device_token') or '')
                slack.error(server_type, msg)

        if slack_data['no'] != '':
            slack.send(server_type, slack_data)
    except Exception as e:
        msg = f"{traceback.format_exc()} {data}"
        error_log(msg, '')
        slack.error(server_type, f"달력 푸시 전송 실패: {e}")


def _process_scheduled_push_queue(start_ts):
    """소식/공지/식단표/프로그램/앨범 등 미래 예약 게시 푸시 큐 처리"""
    try:
        due_rows = execute(
            "SELECT q.id, q.home_no, q.source_type, q.source_id, q.push_type, "
            "q.sender_home_user, q.receiver_user, q.receiver_home_user, "
            "q.title, q.body, q.retry_count, "
            "u.platform, u.device_token, u.name AS user_name, "
            "IFNULL(asa.endpoint_arn, '') AS endpoint_arn "
            "FROM scheduled_push_queue q "
            "LEFT JOIN user u ON q.receiver_user = u.no "
            f"LEFT JOIN {_sns_arn_table()} asa ON u.device_token = asa.device_token "
            "WHERE q.status = 0 AND q.send_at <= NOW() "
            "ORDER BY q.send_at ASC, q.id ASC LIMIT 200;",
            dictionary=True,
        ).fetchall() or []

        if not due_rows:
            return

        # 중복 발송 방지용 상태 선점
        ids = [int(r['id']) for r in due_rows]
        ph = ','.join(['%s'] * len(ids))
        execute(
            f"UPDATE scheduled_push_queue SET status = 4, updated_at = NOW() "
            f"WHERE id IN ({ph}) AND status = 0;",
            tuple(ids),
        )
        commit()

        notified_sources = set()
        for row in due_rows:
            q_id = int(row['id'])
            src_key = (int(row['home_no']), row['source_type'], int(row['source_id']))

            # 게시판 예약글 게시 시점에 알림함/새글 뱃지 반영 (source 단위 1회)
            if src_key not in notified_sources:
                notified_sources.add(src_key)
                if row['source_type'] == 'news':
                    execute(
                        "UPDATE home_user_dot A JOIN home_user B ON A.home_user = B.no "
                        "SET A.m_news_new = NOW() "
                        "WHERE A.home = %s AND A.home_user != %s AND B.deactivated = 0;",
                        (row['home_no'], row['sender_home_user']),
                    )

            if row['source_type'] == 'news' and int(row.get('receiver_home_user') or 0) > 0:
                execute(
                    "INSERT INTO home_user_notice("
                    "home_user, from_home_user, type, from_type, from_no, arg1, created, updated) "
                    "VALUES(%s, %s, %s, 1, %s, %s, NOW(), NOW()) "
                    "ON DUPLICATE KEY UPDATE type=VALUES(type), arg1=VALUES(arg1), updated=VALUES(updated);",
                    (
                        row['receiver_home_user'],
                        row['sender_home_user'],
                        row['push_type'] or 1,
                        row['source_id'],
                        (row.get('body') or '')[:100],
                    ),
                )

            try:
                if row.get('device_token') and int(row.get('receiver_user') or 0) > 0:
                    _publish_sns_to_user(
                        data=row,
                        title=row.get('title') or '새 소식',
                        body=row.get('body') or '',
                        push_type_val=row.get('push_type') or 1,
                        target_no=row.get('source_id') or 0,
                        sender_hu=row.get('sender_home_user') or 0,
                    )
                    access_log({
                        'result': 'OK_QUEUE',
                        'platform': row.get('platform') or 'iOS',
                        'device_token': row.get('device_token') or '',
                        'finish_time': f"{time.time() - start_ts:.4f}s",
                    })
                execute(
                    "UPDATE scheduled_push_queue SET status = 1, sent_at = NOW(), updated_at = NOW() "
                    "WHERE id = %s;",
                    (q_id,),
                )
                commit()
            except Exception as send_err:
                rollback()
                next_retry = int(row.get('retry_count') or 0) + 1
                next_status = 3 if next_retry >= 3 else 0
                execute(
                    "UPDATE scheduled_push_queue "
                    "SET status = %s, retry_count = %s, last_error = %s, updated_at = NOW() "
                    "WHERE id = %s;",
                    (next_status, next_retry, str(send_err)[:500], q_id),
                )
                commit()
                error_log(f"예약 큐 발송 오류(id={q_id}): {send_err}", row.get('device_token') or '')
    except Exception as e:
        rollback()
        error_log(f"scheduled_push_queue 조회 오류:\n{traceback.format_exc()}", '')
        slack.error(server_type, f"예약 푸시 큐 처리 실패: {e}")


def daemon():
    try:
        pid = os.fork()
        if pid > 0:
            sys.exit()
    except OSError as error:
        print(f"Unable to fork. Error: {error.errno} ({error.strerror})")
        sys.exit()

    os.setsid()
    os.chdir('/')
    fd = os.open('/dev/null', os.O_RDWR)
    os.dup2(fd, 0)
    os.dup2(fd, 1)
    os.dup2(fd, 2)


def doTask():
    last_send_time = 0
    while True:
        current_minute = math.trunc(time.time() / 60)
        if last_send_time != current_minute:
            start_ts = time.time()
            now_dt = datetime.datetime.now()
            today_date = now_dt.strftime('%Y-%m-%d')
            today_time = now_dt.strftime('%H:%M')

            _process_calendar_pushes(today_date, today_time, start_ts)
            _process_scheduled_push_queue(start_ts)
            last_send_time = current_minute

        time.sleep(1)


if __name__ == '__main__':
    product = sys.argv[1]
    server_path = sys.argv[2]
    daemonize = sys.argv[3] if len(sys.argv) > 3 else ''

    if daemonize == '-d':
        print('Daemonized.')
        daemon()

    server_type = product
    db_user = os.environ.get('DB_USER', 'root')
    db_password = os.environ.get('DB_PASSWORD', '')

    if product == 'test':
        dbconfig = {'user': db_user, 'password': db_password, 'database': 'hyostory.test', 'host': 'localhost', 'charset': 'utf8mb4'}
        iOS_platform_application_arn = 'arn:aws:sns:ap-northeast-2:210838148108:app/APNS_SANDBOX/hyostory_ios_sandbox'
    elif product == 'summer':
        dbconfig = {'user': db_user, 'password': db_password, 'database': 'hyostory.summer', 'host': 'localhost', 'charset': 'utf8mb4'}
        iOS_platform_application_arn = 'arn:aws:sns:ap-northeast-2:210838148108:app/APNS_SANDBOX/hyostory_ios_sandbox'
    elif product == 'erich':
        dbconfig = {'user': db_user, 'password': db_password, 'database': 'hyostory.erich', 'host': 'localhost', 'charset': 'utf8mb4'}
        iOS_platform_application_arn = 'arn:aws:sns:ap-northeast-2:210838148108:app/APNS_SANDBOX/hyostory_ios_sandbox'
    elif product == 'live':
        dbconfig = {'user': db_user, 'password': db_password, 'database': 'hyostory.live', 'host': 'localhost', 'charset': 'utf8mb4'}
        iOS_platform_application_arn = 'arn:aws:sns:ap-northeast-2:210838148108:app/APNS/hyostory_ios'
    else:
        sys.exit(0)

    doTask()

