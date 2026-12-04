import httpx
from app.core.config import settings


def get_user_headers(access_token: str) -> dict:
    return {
        "apikey": settings.SUPABASE_PUBLISHABLE_KEY,
        "Authorization": f"Bearer {access_token}",
    }


def get_service_headers() -> dict:
    if not settings.SUPABASE_SERVICE_ROLE_KEY:
        raise RuntimeError("SUPABASE_SERVICE_ROLE_KEY is not configured.")

    return {
        "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
    }


async def get_user_profile(access_token: str) -> list[dict]:
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(
            f"{settings.SUPABASE_URL}/rest/v1/profiles",
            headers={
                **get_user_headers(access_token),
                "Accept": "application/json",
            },
            params={"select": "id,display_name,role,created_at"},
        )
        response.raise_for_status()
        return response.json()


async def create_document_record(
    access_token: str,
    payload: dict,
) -> dict:
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            f"{settings.SUPABASE_URL}/rest/v1/documents",
            headers={
                **get_user_headers(access_token),
                "Content-Type": "application/json",
                "Prefer": "return=representation",
            },
            json=payload,
        )
        response.raise_for_status()
        records = response.json()

        if not records:
            raise RuntimeError("Document record was not created.")

        return records[0]


async def update_document_record(
    access_token: str,
    document_id: str,
    payload: dict,
) -> None:
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.patch(
            f"{settings.SUPABASE_URL}/rest/v1/documents",
            headers={
                **get_user_headers(access_token),
                "Content-Type": "application/json",
            },
            params={"id": f"eq.{document_id}"},
            json=payload,
        )
        response.raise_for_status()


async def delete_document_record(
    access_token: str,
    document_id: str,
) -> None:
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.delete(
            f"{settings.SUPABASE_URL}/rest/v1/documents",
            headers=get_user_headers(access_token),
            params={"id": f"eq.{document_id}"},
        )
        response.raise_for_status()


async def consume_rag_message(
    user_id: str,
    daily_limit: int,
) -> dict:
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            (
                f"{settings.SUPABASE_URL}/rest/v1/rpc/"
                "consume_rag_message_for_user"
            ),
            headers={
                **get_service_headers(),
                "Content-Type": "application/json",
            },
            json={"p_user_id": user_id, "p_limit": daily_limit},
        )
        response.raise_for_status()
        records = response.json()

        if not records:
            raise RuntimeError("RAG quota could not be checked.")

        return records[0]


async def release_rag_message(user_id: str) -> None:
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            (
                f"{settings.SUPABASE_URL}/rest/v1/rpc/"
                "release_rag_message_for_user"
            ),
            headers={
                **get_service_headers(),
                "Content-Type": "application/json",
            },
            json={"p_user_id": user_id},
        )
        response.raise_for_status()


async def get_rag_usage(user_id: str, daily_limit: int) -> dict:
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            f"{settings.SUPABASE_URL}/rest/v1/rpc/get_rag_usage_for_user",
            headers={
                **get_service_headers(),
                "Content-Type": "application/json",
            },
            json={"p_user_id": user_id, "p_limit": daily_limit},
        )
        response.raise_for_status()
        records = response.json()

        if not records:
            raise RuntimeError("RAG usage could not be retrieved.")

        return records[0]


async def consume_assistant_quota(
    user_id: str,
    service: str,
    daily_limit: int,
) -> dict:
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            f"{settings.SUPABASE_URL}/rest/v1/rpc/consume_assistant_quota",
            headers={
                **get_service_headers(),
                "Content-Type": "application/json",
            },
            json={
                "p_user_id": user_id,
                "p_service": service,
                "p_limit": daily_limit,
            },
        )
        response.raise_for_status()
        records = response.json()

        if not records:
            raise RuntimeError(
                f"{service} quota could not be checked."
            )

        return records[0]


async def release_assistant_quota(
    user_id: str,
    service: str,
) -> None:
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            f"{settings.SUPABASE_URL}/rest/v1/rpc/release_assistant_quota",
            headers={
                **get_service_headers(),
                "Content-Type": "application/json",
            },
            json={"p_user_id": user_id, "p_service": service},
        )
        response.raise_for_status()


async def get_assistant_quota(
    user_id: str,
    service: str,
    daily_limit: int,
) -> dict:
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            f"{settings.SUPABASE_URL}/rest/v1/rpc/get_assistant_quota",
            headers={
                **get_service_headers(),
                "Content-Type": "application/json",
            },
            json={
                "p_user_id": user_id,
                "p_service": service,
                "p_limit": daily_limit,
            },
        )
        response.raise_for_status()
        records = response.json()

        if not records:
            raise RuntimeError(
                f"{service} quota could not be retrieved."
            )

        return records[0]