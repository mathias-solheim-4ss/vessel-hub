import os
from dataclasses import dataclass

# The well-known Azurite development account. Not a secret.
AZURITE_CONNECTION_STRING = (
    "DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;"
    "AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;"
    "BlobEndpoint=http://127.0.0.1:10000/devstoreaccount1;"
)
LOCAL_DATABASE_URL = "postgresql+psycopg://vessel_hub:vessel_hub@localhost:5432/vessel_hub"


@dataclass(frozen=True)
class Settings:
    database_url: str
    blob_connection_string: str
    blob_container: str = "vessel-hub"

    @classmethod
    def from_env(cls) -> "Settings":
        "Read the settings from the environment. The defaults fit `docker compose` on localhost."
        return cls(
            database_url=os.environ.get("DATABASE_URL", LOCAL_DATABASE_URL),
            blob_connection_string=os.environ.get(
                "BLOB_CONNECTION_STRING", AZURITE_CONNECTION_STRING
            ),
            blob_container=os.environ.get("BLOB_CONTAINER", "vessel-hub"),
        )
