
from datetime import datetime


class NotificationService:

    def __init__(self):
        self.notifications = []

    def send(self, title, message, category="general"):
        notification = {
            "title": title,
            "message": message,
            "category": category,
            "created_at": datetime.now().isoformat(),
            "read": False
        }

        self.notifications.append(notification)

        return notification

    def get_all(self):
        return self.notifications

    def get_unread(self):
        return [
            item for item in self.notifications
            if not item["read"]
        ]

    def mark_as_read(self, index):
        if 0 <= index < len(self.notifications):
            self.notifications[index]["read"] = True
            return True

        return False
