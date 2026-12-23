"""Opt-in short captions. No form values, URLs, placeholders or option text."""

import hashlib
import json
import re
from typing import Any

from .exercises import SELECTOR, short_label

_CAPTIONS = r"""([selector,indices])=>{
 const all=document.querySelectorAll(selector);
 const safe=e=>e &&
   !e.closest('[hidden],[data-private],[aria-hidden=true],[inert],[contenteditable]') &&
   e.getClientRects().length && getComputedStyle(e).visibility==='visible';
 const clean=v=>{
   const s=(v||'').trim().replace(/\s+/g,' ').replace(/[：:* ]+$/,'');
   return /^[a-zA-Z\u4e00-\u9fff ]{1,24}$/.test(s)?s:null;
 };
 const text=e=>safe(e) && !e.matches('input,textarea,select,option,button,output') &&
   !e.children.length?clean(e.textContent):null;
 const heading=text(document.querySelector('h1'));
 return indices.map(i=>{
   const el=all[i];
   if(!safe(el)||!el.matches('input,textarea,select')||
      /password|token|secret|otp|credit.card|one-time-code|cc-|webauthn|transaction/i.test(
       [el.id,el.name,el.type,el.autocomplete].join(' ')))return {};
   const refs=(el.getAttribute('aria-labelledby')||'').trim().split(/\s+/);
   const label=refs[0]?(refs.length===1?text(document.getElementById(refs[0])):null):
     el.hasAttribute('aria-label')?clean(el.getAttribute('aria-label')):text(el.labels?.[0]);
   const section=text(el.closest('fieldset')?.querySelector(':scope > legend'));
   return {label,heading,section};
 });
}"""


def public_caption(value: Any) -> bool:
    return short_label(value) and not re.search(
        r"credential|private key|access key|pin code|password|身份证|银行卡|信用卡|令牌|凭据",
        value,
        re.I,
    )


async def captions(page: Any, indices: list[int]) -> dict[int, dict[str, str]]:
    raw = await page.evaluate(_CAPTIONS, [SELECTOR, indices])
    return {
        i: {
            k: v
            for k, v in row.items()
            if k in ("heading", "section", "label") and public_caption(v)
        }
        for i, row in zip(indices, raw, strict=True)
    }


def caption_digest(row: dict[str, str]) -> str:
    return hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()
