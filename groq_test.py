from dotenv import load_dotenv
from groq import Groq
import os

load_dotenv()

key = os.getenv("GROQ_API_KEY")

try:
    client = Groq(api_key=key)
    models = client.models.list()

    print("Groq API authentication: SUCCESS")
    print("\nAvailable models:")

    for model in models.data:
        print(model.id)

except Exception as e:
    print("Error:", str(e))