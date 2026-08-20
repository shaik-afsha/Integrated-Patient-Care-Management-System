from core.config import settings
from core.database import SessionLocal
from models.models import User

print("Database:", settings.db_name)
print("Host:", settings.db_host)
print("User:", settings.db_user)

try:
    with SessionLocal() as session:
        users = session.query(User).all()

        print("Number of users:", len(users))

        for user in users:
            print(
                user.id,
                user.email,
                user.role,
                user.is_active
            )

except Exception as e:
    print("DATABASE ERROR:", repr(e))