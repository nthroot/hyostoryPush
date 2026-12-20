#!/usr/bin/python3

import os
import requests
import datetime
import traceback
import slack
import push

def send_by_aligo(data):
    send_url = 'https://apis.aligo.in/send/' # 요청을 던지는 URL, 현재는 문자보내기

    # ================================================================== 문자 보낼 때 필수 key값
    # API key, userid, sender, receiver, msg
    # API키, 알리고 사이트 아이디, 발신번호, 수신번호, 문자내용

    testmode = 'N'
    if data['receiver'] == '01012341234':
        testmode = 'Y'
    #release
    sms_data={'key': os.environ.get('ALIGO_API_KEY', ''), #api key
             'userid': os.environ.get('ALIGO_USER_ID', ''), # 알리고 사이트 아이디
             'sender': os.environ.get('ALIGO_SENDER', ''), # 발신번호
             'receiver': data['receiver'], # 수신번호 (,활용하여 1000명까지 추가 가능)
             'msg': data['msg'], #문자 내용
             'msg_type' : data['msg_type'], #메세지 타입 (SMS, LMS)
             'title' : data['title'], #메세지 제목 (장문에 적용)
             'destination' : '01000000000|홍길동', # %고객명% 치환용 입력
    #         #'rdate' : '예약날짜',
    #         #'rtime' : '예약시간',
             'testmode_yn' : testmode #테스트모드 적용 여부 Y/N

    }
    send_response = requests.post(send_url, data=sms_data)

    return send_response.json()

def make_msg(data):
    try:
        alarm_time = str(data['start_date']) + ' ' + str(data['time_origin'])
        alarm_time_dt = datetime.datetime.strptime(alarm_time, '%Y-%m-%d %H:%M:%S')
        month = alarm_time_dt.strftime(f"%m월 ").lstrip("0")
        day = alarm_time_dt.strftime(f"%d일({push.get_days(alarm_time_dt.weekday())}), ").lstrip("0")
        ampm = alarm_time_dt.strftime("%p ").replace('AM', '오전').replace('PM', '오후')
        hourminute = alarm_time_dt.strftime("%I:%M").lstrip("0")
        alarm_time_str = month + day + ampm + hourminute


        title = data['title']
        place = data['place']

        bottom = "\n\n함께 쓰는 캘린더, 코알람입니다."
        bottom += "\n앱스토어에서 '코알람'을 검색하거나"
        bottom += "\n앱 설치: https://coalarm.app"
        bottom += "\n위 링크로 앱을 설치할 수 있어요."

        msg = top(data)
        msg += f"\n\n제목: {title}"
        msg += f"\n일시: {alarm_time_str}"
        if place:
            msg += f"\n장소: {place}"
        msg += bottom
        print(msg)
    except Exception as error:
        print(f'make_msg error : {error}')

    return msg

def top(data):
    msg = ''
    time_reminder = ['1분', '5분', '10분', '20분', '30분', '40분', '50분', \
            '1시간', '2시간', '3시간', '4시간', '12시간', '24시간']
    day_reminder = ['오늘', '하루 전', '이틀 전', '사흘 전', '1주일 전', '2주일 전', '한 달 전']

    if push.AlarmPush(data['type']) == push.AlarmPush.start:
        msg = '시작 시간입니다.'
    elif push.AlarmPush(data['type']) == push.AlarmPush.end:
        msg = '종료 시간입니다.'
    elif push.AlarmPush(data['type']) == push.AlarmPush.startReminder:
        msg =  '시작 ' + time_reminder[data['push_arg']] + ' 전입니다.'
    elif push.AlarmPush(data['type']) == push.AlarmPush.startAfter:
        msg =  '시작 ' + time_reminder[data['push_arg']] + ' 후입니다.'
    elif push.AlarmPush(data['type']) == push.AlarmPush.endReminder:
        msg =  '종료 ' + time_reminder[data['push_arg']] + ' 전입니다.'
    elif push.AlarmPush(data['type']) == push.AlarmPush.endAfter:
        msg =  '종료 ' + time_reminder[data['push_arg']] + ' 후입니다.'
    elif push.AlarmPush(data['type']) == push.AlarmPush.more:
        msg =  day_reminder[int(data['push_arg']/10)] + '입니다.'
    elif push.AlarmPush(data['type']) == push.AlarmPush.allday:
        msg =  day_reminder[int(data['push_arg']/10)] + '입니다.'
    else:
        msg = ''

    return msg

def send(server_type, data):
    try:
        title = ''
        msg_type = "LMS"
        msg = data['msg']
        #sender = data['sender']
        receiver = data['receiver']

        sms_data = {"receiver": receiver, "title": title, "msg": msg, "msg_type": msg_type}
        result_json = send_by_aligo(sms_data)

        #{'result_code': '1', 'message': 'success', 'msg_id': '769851897', 'success_cnt': 1, 'error_cnt': 0, 'msg_type': 'LMS'}
        #{'result_code': -101, 'message': '받는이가 설정되지 못하였습니다.', 'error_cnt': 1}
        if result_json['result_code'] == '1':
            slack.send(server_type, {'type':'sms', 'time': datetime.datetime.now().strftime('%H:%M'), 'msg': f'문자 전송 ({receiver})\n{msg}'})
        else:
            slack.error(server_type, f"{result_json['message']}({receiver})\n{msg}")

    except Exception as e:
        #server.error({'ip': ['-','-'], 'fd': '', 'work': 'sms_send', 'msg': f"{traceback.format_exc()}\n"})
        slack.error(server_type, f"문자 전송 오류 ({receiver}) {e}\n{msg}")

