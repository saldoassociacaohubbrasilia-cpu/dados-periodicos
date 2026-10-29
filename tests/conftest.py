import os
import sys

# Os testes não tocam no banco nem na API do Google — mas app.config
# exige essas variáveis pra importar. Valores falsos, só pra subir.
os.environ.setdefault("DATABASE_URL", "postgresql://teste:teste@localhost:5432/teste")
os.environ.setdefault("LUDOS_API_KEY", "teste")
os.environ.setdefault("JWT_SECRET_KEY", "teste")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
