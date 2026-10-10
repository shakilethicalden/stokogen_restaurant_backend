import os
import django
from django.contrib.auth import get_user_model

# Set up Django settings
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "stokogen_restaurant_backend.settings")
django.setup()
User = get_user_model()

username = "shakil@ethicalden.com"
email = "shakil@ethicalden.com"
password = "EDN@123456"

if not User.objects.filter(username=username).exists():
    user = User.objects.create_superuser(username, email, password)
    user.role = 'SUPER_ADMIN'
    user.save()

    print("Superuser with SuperAdmin role and profile created successfully!")
else:
    print("Superuser already exists!")
