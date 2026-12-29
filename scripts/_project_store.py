"""Atomic JSON persistence, stable digests and page identity matching."""
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
import time


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf8", delete=False) as f:
        tmp = Path(f.name)
        try:
            json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.flush()
        except Exception:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        for attempt in range(6):
            try:
                tmp.replace(path)
                break
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(.08 * (attempt + 1))
    finally:
        tmp.unlink(missing_ok=True)


def digest(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def identify(pages, choices, previous=()):
    """Match unchanged pages first, then titles, then edits in the same slot."""
    import secrets
    old = list(previous)
    assigned = {}
    used = set()
    occurrences = {}
    legacy = []
    for i,p in enumerate(pages):
        values=[p.get(k) for k in ("layout","title","lines","note","second")]
        signature=json.dumps(values,ensure_ascii=False)
        count=occurrences.get(signature,0)
        occurrences[signature]=count+1
        legacy.append(hashlib.sha256((signature+str(count)).encode()).hexdigest()[:20])
        p["match_digest"]=digest(values)
        if p.get("page_id"):
            assigned[i]=dict(p,layout=p.get("_identified_layout",p["layout"]))
            used.add(p["page_id"])
    for field in ("match_digest","title",None):
        for i,p in enumerate(pages):
            if i in assigned:
                continue
            candidates=[(abs(i-j),j,q) for j,q in enumerate(old) if q["page_id"] not in used
                        and (q.get(field)==p.get(field) if field else j==i)]
            if candidates:
                q=min(candidates)[2]
                assigned[i]=q
                used.add(q["page_id"])
    reserved=used | {p["page_id"] for p in old}
    for i,p in enumerate(pages):
        prior=assigned.get(i,{})
        key=prior.get("page_id") or f"p-{i+1:04}"
        if not prior and key in reserved:
            key="p-"+secrets.token_hex(8)
        reserved.add(key)
        alt=choices.get(key,choices.get(legacy[i],prior.get("alternate",False))) is True
        override=prior.get("layout_override")
        locked=prior.get("locked",False)
        if locked:
            alt=prior.get("alternate",False)
        if prior and prior["layout"]!=p["layout"]:
            if locked:
                raise ValueError(f"第 {i+1} 页「{p['title']}」已锁定，内容结构改变，请先解锁。")
            alt,override=False,None
            p.setdefault("fixes",[]).append("内容结构变化，已重新选择适用版式")
        p.update(page_id=key,alternate=alt,locked=locked,layout_override=override,
                 _identified_layout=p["layout"],content_digest=digest([p["match_digest"],p.get("source"),p.get("image")]))
        if alt:
            p.setdefault("fixes",[]).append("应用已选择的单页版式")
