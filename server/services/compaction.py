"""Sohbet kompaktlama (ozetleme) DB islemleri.

Pencereye sigmayan eski mesajlar bir ozete katlanir. Ozet YALNIZ modele giden
baglam icindir: mesajlar DB'de oldugu gibi kalir (kullanici tum gecmisi gorur),
ozet `chats.summary` alaninda, ozetlenen onek ise `chats.summarized_count`
imleciyle (aktif yol uzerindeki indeks) tutulur. Ozet uretimi (model cagrisi)
`server.chat.summarize_overflow` icinde; burada yalniz DB tarafi var.

ESKI HATA: ozetlenen mesajlar siliniyor, ozet parent'siz yeni bir 'system'
mesaji olarak ekleniyordu. Dallanma agacinda aktif yol bu yeni koke kaydigi
icin kalan mesajlar da gorunmez oluyor, ekranda yalniz ozet kaliyordu.
"""
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import Chat, Message
from .text_utils import estimate_tokens


def valid_cursor(c: Chat, path_len: int) -> tuple[str, int]:
    """(ozet, imleç). Imleç aktif yola sigmiyorsa (dal degisti/silindi) ozet yok sayilir."""
    sc = c.summarized_count or 0
    if 0 <= sc <= path_len:
        return c.summary or "", sc
    return "", 0


def context_tokens(path: list[Message], summary: str, sc: int) -> int:
    """Modele gidecek baglamin tahmini token toplami: sistem + ozet + ozetlenmemis kuyruk."""
    total = estimate_tokens(summary) if summary else 0
    start = sc
    if path and path[0].role == "system":
        total += path[0].tokens or 0
        start = max(sc, 1)
    return total + sum(m.tokens or 0 for m in path[start:])


def reset_summary(c: Chat) -> None:
    """Ozet artik aktif yolla ortusmuyor (eski bir mesaj duzenlendi/dal degisti)."""
    c.summary = ""
    c.summarized_count = 0


async def apply_compaction_db(
    db: AsyncSession,
    c: Chat,
    all_messages: list[Message],
    summary: str,
    new_sc: int,
) -> dict:
    """Ozeti ve imleci sohbete yazar, baglam token sayacini gunceller. Mesaj SILMEZ.

    Parametreler:
      db           : aktif async oturum (imza uyumu icin; burada sorgu yok)
      c            : sohbet ORM nesnesi (yerinde guncellenir)
      all_messages : sohbetin AKTIF YOLU (eskiden yeniye)
      summary      : uretilen (onceki ozetle birlestirilmis) ozet metni
      new_sc       : `all_messages` icinde bu indekse kadar olanlar ozete katlandi

    NOT: Index uzayinin `all_messages` ile birebir hizali olmasi sarttir; cagiran
    taraf ozeti RAG/web baglami EKLENMEMIS temiz gecmis uzerinde hesaplamalidir.
    """
    new_sc = max(0, min(new_sc, len(all_messages)))
    c.summary = summary
    c.summarized_count = new_sc
    c.token_count = context_tokens(all_messages, summary, new_sc)
    return {"summary": summary, "summarized_count": new_sc, "token_count": c.token_count}
