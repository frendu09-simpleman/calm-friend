import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import firebase_admin
from firebase_admin import credentials, firestore

KST = timezone(timedelta(hours=9))
NOW_KST = datetime.now(KST)
CUTOFF_MS = int((NOW_KST - timedelta(hours=24)).timestamp() * 1000)


def init_firestore():
    raw_sa = os.environ.get("FIREBASE_SERVICE_ACCOUNT", "").strip()
    if not raw_sa:
        raise RuntimeError("FIREBASE_SERVICE_ACCOUNT 시크릿이 비어 있습니다.")
    cred = credentials.Certificate(json.loads(raw_sa))
    firebase_admin.initialize_app(cred)
    return firestore.client()


def send_telegram(text: str):
    token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise RuntimeError("TELEGRAM_TOKEN 또는 TELEGRAM_CHAT_ID 시크릿이 비어 있습니다.")

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": text,
    }).encode("utf-8")

    req = urllib.request.Request(url, data=payload, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        result = json.loads(resp.read().decode("utf-8"))
        if not result.get("ok"):
            raise RuntimeError(f"텔레그램 전송 실패: {result}")


def main():
    db = init_firestore()

    # 1. 회원 현황 (users)
    users = [doc.to_dict() or {} for doc in db.collection("users").stream()]
    recent_users = [
        u for u in users
        if (u.get("createdAtMs") or u.get("updatedAtMs") or 0) >= CUTOFF_MS
    ]

    # 2. 연결 및 쪽지 현황 (connections, letters)
    connections = [doc.to_dict() or {} for doc in db.collection("connections").stream()]
    accepted_count = sum(1 for c in connections if c.get("status") == "accepted")
    pending_count = sum(1 for c in connections if c.get("status") == "pending")
    letters_count = sum(1 for _ in db.collection("letters").stream())

    # 3. 개발자 문의 (inquiries)
    inquiries = [doc.to_dict() or {} for doc in db.collection("inquiries").stream()]
    recent_inquiries = [
        inq for inq in inquiries
        if (inq.get("createdAtMs") or 0) >= CUTOFF_MS
    ]
    recent_inquiries.sort(key=lambda x: x.get("createdAtMs") or 0, reverse=True)

    # 4. 신고 접수 (reports)
    reports = [doc.to_dict() or {} for doc in db.collection("reports").stream()]
    recent_reports = [
        rep for rep in reports
        if (rep.get("createdAtMs") or 0) >= CUTOFF_MS
    ]
    recent_reports.sort(key=lambda x: x.get("createdAtMs") or 0, reverse=True)

    # 메시지 구성
    date_label = NOW_KST.strftime("%Y-%m-%d %H:%M")
    lines = [
        f"🌿 [잔잔한 벗] 일일 운영 현황 ({date_label} KST)",
        "",
        f"👥 전체 회원: {len(users)}명 (최근 24시간 등록·수정: {len(recent_users)}명)",
        f"🤝 연결된 벗: {accepted_count}쌍 (수락 대기: {pending_count}건)",
        f"✉️ 누적 쪽지: {letters_count}통",
        f"💬 개발자 문의: 전체 {len(inquiries)}건 (새 문의 {len(recent_inquiries)}건)",
        f"🚨 신고 접수: 전체 {len(reports)}건 (새 신고 {len(recent_reports)}건)",
    ]

    if recent_users:
        lines.append("")
        lines.append("🆕 최근 24시간 등록·수정 회원:")
        for u in recent_users[:5]:
            nick = u.get("nickname", "이름없음")
            region = u.get("region", "-")
            age = u.get("ageGroup", "-")
            lines.append(f"  - {nick} ({region} · {age})")

    if recent_inquiries:
        lines.append("")
        lines.append("📩 새로 들어온 문의:")
        for inq in recent_inquiries[:5]:
            cat = inq.get("category", "문의")
            nick = inq.get("nickname", "회원")
            body = (inq.get("body") or "").replace("\n", " ")[:60]
            lines.append(f"  - [{cat}] {nick}: {body}")

    if recent_reports:
        lines.append("")
        lines.append("⚠️ 새로 들어온 신고:")
        for rep in recent_reports[:5]:
            target = rep.get("targetName", "대상미상")
            reason = rep.get("reason", "사유없음")
            detail = (rep.get("detail") or "").replace("\n", " ")[:50]
            extra = f" ({detail})" if detail else ""
            lines.append(f"  - 대상: {target} / {reason}{extra}")

    send_telegram("\n".join(lines))
    print("일일 운영 현황 텔레그램 전송 완료")


if __name__ == "__main__":
    main()
