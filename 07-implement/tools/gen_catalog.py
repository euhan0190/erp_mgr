"""ERP(SigmaERP/HCM) 백엔드 소스에서 'API ↔ 메뉴 권한' 카탈로그를 만든다.

사용: python tools/gen_catalog.py [HCM 백엔드 java 루트] [출력 json]
  기본값: C:/projects/claude/hcm/07-implement/backend/src/main/java  →  erpmgr/catalog/catalog.json

컨트롤러마다
  - 클래스 @RequestMapping 접두 경로 + 메서드 @Get/Post/Put/Delete/PatchMapping 경로
  - 메서드 본문(과 그 메서드가 부르는 같은 클래스의 보조 메서드)의 guard.requireMenu(...)/requireWrite(...) 인자
    → 메뉴 코드(문자열 또는 클래스 상수), requireWrite 면 write=True
  - guard.requireRole(...) → roles
  - @PathVariable·@RequestParam·@RequestBody 인자(이름·타입·필수), 본문 record 의 필드
를 모은다. erpmgr 는 이 카탈로그로 'Claude 가 로그인 사용자의 메뉴 권한 안의 API 만' 부르게 한다.
메뉴 검사가 없는 API 는 menus=[] 로 남기고, erpmgr 가 자가서비스(self) 목록 등 정해진 것만 허용한다.
"""
import json
import re
import sys
from pathlib import Path

DEFAULT_SRC = Path("C:/projects/claude/hcm/07-implement/backend/src/main/java")
DEFAULT_OUT = Path(__file__).resolve().parent.parent / "erpmgr" / "catalog" / "catalog.json"

MAP_RE = re.compile(r"@(Get|Post|Put|Delete|Patch|Request)Mapping\b(\s*\((?P<args>(?:[^()]|\([^()]*\))*)\))?")
STR_RE = re.compile(r'"((?:[^"\\]|\\.)*)"')
CONST_RE = re.compile(r"static\s+final\s+String\s+([^;]+);")
GUARD_RE = re.compile(r"\b(?:guard|access|accessGuard)\.(requireMenu|requireWrite|requireRole)\s*\(((?:[^()]|\([^()]*\))*)\)")
METHOD_SIG_RE = re.compile(
    r"(?:public|private|protected|static|final|synchronized|\s)+[\w<>\[\],.?\s]+?\s+(\w+)\s*\(", re.S)


def strip_comments(src: str) -> str:
    """주석을 같은 길이의 공백으로 바꾼다(문자열 안의 // 는 보존)."""
    out, i, n = [], 0, len(src)
    while i < n:
        c = src[i]
        if c == '"':
            if src.startswith('"""', i):           # 텍스트 블록
                j = src.find('"""', i + 3)
                j = n if j < 0 else j + 3
            else:
                j = i + 1
                while j < n and src[j] != '"':
                    j += 2 if src[j] == "\\" else 1
                j += 1
            out.append(src[i:j]); i = j
        elif c == "'":
            j = i + 1
            while j < n and src[j] != "'":
                j += 2 if src[j] == "\\" else 1
            out.append(src[i:j + 1]); i = j + 1
        elif src.startswith("//", i):
            j = src.find("\n", i)
            j = n if j < 0 else j
            out.append(" " * (j - i)); i = j
        elif src.startswith("/*", i):
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append(re.sub(r"[^\n]", " ", src[i:j])); i = j
        else:
            out.append(c); i += 1
    return "".join(out)


def match_brace(src: str, i: int) -> int:
    """src[i] == '{' 의 짝 '}' 위치. 문자열은 건너뛴다."""
    depth, n = 0, len(src)
    while i < n:
        c = src[i]
        if c == '"':
            if src.startswith('"""', i):
                j = src.find('"""', i + 3); i = n if j < 0 else j + 3; continue
            i += 1
            while i < n and src[i] != '"':
                i += 2 if src[i] == "\\" else 1
        elif c == "'":
            i += 1
            while i < n and src[i] != "'":
                i += 2 if src[i] == "\\" else 1
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return n - 1


def match_paren(src: str, i: int) -> int:
    depth, n = 0, len(src)
    while i < n:
        c = src[i]
        if c == '"':
            i += 1
            while i < n and src[i] != '"':
                i += 2 if src[i] == "\\" else 1
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return n - 1


def mapping_paths(args: str | None) -> list[str]:
    if not args:
        return [""]
    a = args.strip()
    m = re.search(r"\b(?:value|path)\s*=\s*(\{[^}]*\}|\"(?:[^\"\\]|\\.)*\")", a)
    if m:
        part = m.group(1)
    elif re.match(r"^\s*(\{|\")", a):
        part = a.split(",")[0] if a.startswith('"') else a[:a.find("}") + 1]
    else:
        return [""]
    paths = STR_RE.findall(part)
    return paths or [""]


def mapping_method(kind: str, args: str | None) -> list[str]:
    if kind != "Request":
        return [kind.upper()]
    ms = re.findall(r"RequestMethod\.(\w+)", args or "")
    return ms or ["GET"]


def parse_constants(src: str) -> dict[str, list[str]]:
    consts: dict[str, list[str]] = {}
    for m in re.finditer(r"static\s+final\s+String\s*\[\]\s*(\w+)\s*=\s*(?:new\s+String\s*\[\]\s*)?\{([^}]*)\}", src):
        consts[m.group(1)] = STR_RE.findall(m.group(2))
    for m in CONST_RE.finditer(src):
        for part in re.split(r",(?=\s*\w+\s*=)", m.group(1)):
            mm = re.match(r"\s*(\w+)\s*=\s*\"([^\"]*)\"\s*$", part)
            if mm:
                consts[mm.group(1)] = [mm.group(2)]
    return consts


def guard_info(body: str, consts: dict[str, str]):
    menus, roles, write = [], [], False
    for m in GUARD_RE.finditer(body):
        kind, args = m.group(1), m.group(2)
        vals = STR_RE.findall(args)
        for ident in re.findall(r"\b([A-Z][A-Z0-9_]*)\b", STR_RE.sub("", args)):
            if ident in consts:
                vals += consts[ident]
        if kind == "requireRole":
            roles += vals
        else:
            menus += vals
            write = write or kind == "requireWrite"
    return menus, roles, write


def parse_params(sig: str) -> tuple[list[dict], str | None]:
    """메서드 인자 → [{name,in,type,required}], 본문 타입."""
    params, body_type = [], None
    depth, cur, parts = 0, "", []
    for c in sig:
        if c in "(<{":
            depth += 1
        elif c in ")>}":
            depth -= 1
        if c == "," and depth == 0:
            parts.append(cur); cur = ""
        else:
            cur += c
    if cur.strip():
        parts.append(cur)
    for p in parts:
        p = " ".join(p.split())
        ann = re.findall(r"@(\w+)(?:\(([^)]*)\))?", p)
        rest = re.sub(r"@\w+(?:\([^)]*\))?", "", p).replace("final ", "").strip()
        toks = rest.rsplit(" ", 1)
        if len(toks) != 2:
            continue
        typ, name = toks
        for a, aargs in ann:
            if a in ("PathVariable", "RequestParam"):
                nm = STR_RE.findall(aargs or "")
                mm = re.search(r"(?:name|value)\s*=\s*\"([^\"]+)\"", aargs or "")
                pname = mm.group(1) if mm else (nm[0] if nm and "=" not in (aargs or "").split('"')[0] else name)
                req = a == "PathVariable" or ("required = false" not in (aargs or "") and "required=false" not in (aargs or "")
                                             and "defaultValue" not in (aargs or "") and not typ.startswith("Optional"))
                if typ.startswith("MultipartFile"):
                    pin = "file"
                else:
                    pin = "path" if a == "PathVariable" else "query"
                params.append({"name": pname, "in": pin, "type": typ, "required": bool(req)})
            elif a == "RequestBody":
                body_type = typ
            elif a == "RequestPart":
                params.append({"name": name, "in": "file", "type": typ, "required": True})
    return params, body_type


def record_fields(src: str, typ: str | None) -> list[str] | None:
    if not typ:
        return None
    base = typ.split("<")[0].split(".")[-1]
    m = re.search(r"record\s+" + re.escape(base) + r"\s*\(", src)
    if not m:
        return None
    end = match_paren(src, m.end() - 1)
    inner = src[m.end():end]
    fields = []
    for p in re.split(r",(?![^<]*>)", inner):
        p = re.sub(r"@\w+(?:\([^)]*\))?", "", p).strip()
        if p:
            fields.append(" ".join(p.split()))
    return fields


def parse_file(path: Path, root: Path) -> list[dict]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    if "@RestController" not in raw and "@Controller" not in raw:
        return []
    src = strip_comments(raw)
    consts = parse_constants(src)
    cm = re.search(r"\bclass\s+(\w+)", src)
    if not cm:
        return []
    cls = cm.group(1)
    head = src[:cm.start()]
    prefixes = [""]
    for m in MAP_RE.finditer(head):
        if m.group(1) == "Request":
            prefixes = mapping_paths(m.group("args"))
    cls_open = src.find("{", cm.end())
    body_all = src[cls_open:match_brace(src, cls_open) + 1]

    # 같은 클래스 메서드: 이름 → (본문, 직접 guard, 호출하는 메서드명)
    methods: dict[str, list[tuple[str, int, int]]] = {}
    for m in METHOD_SIG_RE.finditer(body_all):
        name = m.group(1)
        if name in ("if", "for", "while", "switch", "catch", "return", "new", "synchronized"):
            continue
        p_end = match_paren(body_all, m.end() - 1)
        k = p_end + 1
        while k < len(body_all) and body_all[k] in " \t\r\n":
            k += 1
        if body_all.startswith("throws", k):
            k = body_all.find("{", k)
        if k < 0 or k >= len(body_all) or body_all[k] != "{":
            continue
        b_end = match_brace(body_all, k)
        methods.setdefault(name, []).append((body_all[m.start():b_end + 1], m.start(), b_end))

    def helper_guards(body: str, seen: set[str], depth=0):
        menus, roles, write = guard_info(body, consts)
        if depth > 2:
            return menus, roles, write
        for call in set(re.findall(r"(?<![.\w])(\w+)\s*\(", body)):
            if call in seen or call not in methods:
                continue
            seen.add(call)
            for hb, _, _ in methods[call]:
                if MAP_RE.search(hb[:200]):
                    continue
                m2, r2, w2 = helper_guards(hb, seen, depth + 1)
                menus += m2; roles += r2; write = write or w2
        return menus, roles, write

    eps = []
    for m in MAP_RE.finditer(body_all):
        kind = m.group(1)
        if kind == "Request" and body_all[:m.start()].strip() == "{":
            continue
        # 어노테이션 뒤 첫 메서드
        sm = METHOD_SIG_RE.search(body_all, m.end())
        if not sm:
            continue
        name = sm.group(1)
        p_end = match_paren(body_all, sm.end() - 1)
        sig = body_all[sm.end():p_end]
        b_start = body_all.find("{", p_end)
        b_end = match_brace(body_all, b_start)
        body = body_all[b_start:b_end + 1]
        menus, roles, write = helper_guards(body, {name})
        params, body_type = parse_params(sig)
        rel = str(path.relative_to(root)).replace("\\", "/")
        line = raw.count("\n", 0, cls_open + m.start()) + 1
        for pre in prefixes:
            for sub in mapping_paths(m.group("args")):
                full = ("/" + (pre.strip("/") + "/" + sub.strip("/")).strip("/")).rstrip("/") or "/"
                for http in mapping_method(kind, m.group("args")):
                    eps.append({
                        "method": http, "path": full, "controller": cls, "handler": name,
                        "menus": sorted(set(menus)), "write": write, "roles": sorted(set(roles)),
                        "params": params, "body": body_type,
                        "bodyFields": record_fields(src, body_type),
                        "multipart": "MULTIPART" in (m.group("args") or "") or any(p["in"] == "file" for p in params),
                        "src": f"{rel}:{line}",
                    })
    return eps


def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SRC
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_OUT
    eps = []
    for f in sorted(root.rglob("*.java")):
        eps += parse_file(f, root)
    eps = [e for e in eps if e["path"].startswith("/api/") and not e["path"].startswith("/api/v1/")]
    seen, uniq = set(), []
    for e in eps:
        k = (e["method"], e["path"])
        if k not in seen:
            seen.add(k); uniq.append(e)
    uniq.sort(key=lambda e: (e["path"], e["method"]))
    # 탭으로 흡수된 화면 → 권한을 따를 메뉴(MenuAccess.TAB_OF)
    tab_of = {}
    for f in root.rglob("MenuAccess.java"):
        m = re.search(r"String\[\]\[\]\s*pairs\s*=\s*\{(.*?)\};", f.read_text(encoding="utf-8"), re.S)
        if m:
            for a, b in re.findall(r"\{\s*\"([^\"]+)\"\s*,\s*\"([^\"]+)\"\s*\}", m.group(1)):
                tab_of[a] = b
    # 공통 화면 API(/api/screens/{code}/…): 경로의 code 가 곧 메뉴 코드(ScreenService.require → canAccess(code))
    for e in uniq:
        if e["path"].startswith("/api/screens/{code}"):
            e["menuParam"] = "code"
            e["write"] = e["method"] != "GET"
    screens = {}
    for f in root.rglob("*.java"):
        txt = f.read_text(encoding="utf-8", errors="replace")
        ms = list(re.finditer(r"new\s+ScreenDef\(\s*\"([0-9A-Za-z-]+)\"\s*,\s*\"([^\"]+)\"\s*\)", txt))
        for i, m in enumerate(ms):
            end = ms[i + 1].start() if i + 1 < len(ms) else len(txt)
            semi = txt.find(";", m.end())
            chain = txt[m.end():min(end, semi if semi >= 0 else end)]
            d = re.search(r"\.desc\(\s*\"((?:[^\"\\]|\\.)*)\"", chain)
            screens[m.group(1)] = {"title": m.group(2), "readOnly": ".readOnly()" in chain or ".sql(" in chain,
                                   "desc": d.group(1) if d else None}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"source": str(root), "count": len(uniq), "tabOf": tab_of,
                               "screens": dict(sorted(screens.items())), "endpoints": uniq},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    guarded = sum(1 for e in uniq if e["menus"])
    print(f"endpoints={len(uniq)} menu-guarded={guarded} unguarded={len(uniq) - guarded} -> {out}")


if __name__ == "__main__":
    main()
