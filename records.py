"""Project-only Markdown exchange. No schema changes or executable markup."""
import hashlib
import json
import re
from uuid import UUID, uuid5

from fastapi import HTTPException
from decisions import Profile, Decision, context, save, ensure
from tasks import check_project

HEADER = "---\ndocument_type: project-planner-records\nformat_version: 1\n---\n# 프로젝트 기록"
PROFILE = dict(zip(("intro","stack","environment","principles","resources","note"),
                   ("프로젝트 소개 및 개발 목표","기술 스택 및 버전","개발 환경","작업 원칙 및 주요 제약","관련 자료 및 참고 문서","사용자 지정 인계 메모")))
FIELDS = dict(title="제목",status="상태",task_ids="연결 작업",body="결정 내용",background="문제 및 배경",
              alternatives="검토한 대안",reason="결정 이유",risks="남은 위험 및 후속 작업",
              commits="관련 커밋",files="관련 파일",replaces="이전 결정 대체",protected="보호 기록")
BASE = "@profile"


def parse(source, codes=()):
    lines = source.removeprefix("\ufeff").replace("\r\n","\n").split("\n")
    ensure(len(source)<=4000000 and "\n".join(lines[:5])==HEADER, "프로젝트 기록 v1 헤더와 크기(400만 자)를 확인하세요.")
    result = {}
    section = key = None
    i = 5
    while i < len(lines):
        line = lines[i]
        i += 1
        if not line.strip():
            continue
        if line in ("## 기본 정보","## 의사결정"):
            section = line
            key = BASE if line=="## 기본 정보" else None
            if key:
                ensure(key not in result,"기본 정보 중복")
                result[key] = {}
            continue
        if section=="## 의사결정" and line.startswith("### "):
            key = line[4:]
            ensure(re.fullmatch(r"[a-zA-Z0-9_-]{1,80}",key) and key not in result, f"{i}행 결정 ID 중복 또는 오류")
            result[key] = {}
            continue
        labels = PROFILE if key==BASE else FIELDS
        prefix = "### " if key==BASE else "#### "
        field = next((k for k,v in labels.items() if prefix+v==line),None)
        ensure(key and field and field not in result[key],f"{i}행 제목이나 필드 중복을 확인하세요.")
        ensure(i<len(lines) and re.fullmatch("~{3,}(?:json)?",lines[i]),f"{i+1}행에 ~~~ 구분선이 필요합니다.")
        encoded = lines[i].endswith("json")
        fence = lines[i].removesuffix("json")
        start = i = i+1
        while i<len(lines) and lines[i]!=fence:
            i+=1
        ensure(i<len(lines),f"{start}행 블록을 닫으세요.")
        value = "\n".join(lines[start:i])
        if encoded:
            try:
                value=json.loads(value)
            except ValueError:
                raise HTTPException(422,"JSON 문자열을 확인하세요.")
            ensure(isinstance(value,str),"문자열만 허용됩니다.")
        if field=="task_ids":
            if not value.startswith("["):
                ensure(not any(re.search(r"[,\s]",code) and code in value for code in codes),
                       "구분자가 있는 작업 ID는 JSON 문자열 배열로 입력하세요.")
            try:
                ids = json.loads(value) if value.startswith("[") else re.split(r"[,\s]+",value.strip()) if value.strip() else []
                ensure(isinstance(ids,list) and all(isinstance(x,str) and x for x in ids),"작업 ID 목록 오류")
                value = list(dict.fromkeys(ids))
            except ValueError:
                raise HTTPException(422,"작업 ID 배열 오류")
        result[key][field]=value
        i+=1
    ensure(result and len(result)-int(BASE in result)<=500 and all(result.values()),"빈 항목 또는 결정 500건 초과")
    return result


def alias(uid):
    return "DEC-"+hashlib.sha256(uid.encode()).hexdigest()[:24]


def state(db,pid):
    check_project(db,pid)
    data=context(db,pid)
    tasks=[tuple(r) for r in db.execute("SELECT id,code,revision FROM tasks WHERE project_id=? ORDER BY id",(pid,))]
    return data,tasks


def export(db,pid,options):
    data,tasks=state(db,pid)
    codes={k:v for k,v,_ in tasks}
    ids=set(options["ids"])
    lines=[HEADER]
    def write(values,labels,prefix):
        for k,label in labels.items():
            if k not in values:
                continue
            v=values[k]
            fence="~"*max(3,1+max(map(len,re.findall(r"~+",v)),default=0))
            if "\r" in v or "\x00" in v:
                lines.extend([prefix+label,fence+"json",json.dumps(v,ensure_ascii=False),fence])
            else:
                lines.extend([prefix+label,fence,v,fence])
    if options["profile"]:
        lines.append("## 기본 정보")
        write(data["profile"],PROFILE,"### ")
    rows=[r for r in data["rows"] if r["id"] in ids]
    ensure(len(ids)==len(rows) and len(ids)<=500 and (ids or options["profile"]),"출력 범위를 확인하세요.")
    if rows:
        lines.append("## 의사결정")
    for r in rows:
        lines.append("### "+alias(r["id"]))
        prior=[alias(previous["id"]) for previous in data["rows"] if previous["successor"]==r["id"]]
        if len(prior)==1:
            r["replaces"]=prior[0]
        if r["archived_at"] or r["successor"]:
            r["protected"]="보관" if r["archived_at"] else "대체됨"
        write(dict(r,task_ids=json.dumps([codes[t] for t in r["task_ids"]],ensure_ascii=False)),FIELDS,"#### ")
    ensure(len("\n".join(lines))<4000000,"나누어 내보내세요.")
    return "\n".join(lines)+"\n"


def exchange(db,pid,body,now):
    source=body.get("source","")
    data,tasks=state(db,pid)
    doc=parse(source,[code for _,code,_ in tasks])
    token=hashlib.sha256(json.dumps([pid,source,data,tasks],ensure_ascii=False).encode()).hexdigest()
    rows={r["id"]:r for r in data["rows"]}
    aliases={alias(k):k for k in rows}
    ensure(len(aliases)==len(rows),"외부 식별자 충돌")

    def resolve(k):
        generated=str(uuid5(UUID(pid),"records/v1/"+k))
        ensure(k not in aliases or generated not in rows or generated==aliases[k],"외부 식별자 충돌")
        return aliases.get(k,generated)
    codes={}
    for uid,code,_ in tasks:
        codes.setdefault(code,[]).append(uid)
    names={uid:code for uid,code,_ in tasks}
    plan=[]
    targets={}
    for key,patch in doc.items():
        base=key==BASE
        uid=resolve(key)
        ensure(uid not in targets,"서로 다른 ID가 같은 결정을 가리킵니다.")
        targets[uid]=key
        old=data["profile"] if base else rows.get(uid)
        issues=[]
        if not old and not base and sum(v.get("title")==patch.get("title") for v in doc.values())>1:
            issues.append("문서에 같은 제목이 여러 개 있습니다. ID별로 별도 생성됩니다.")
        if key.startswith("DEC-") and re.fullmatch("DEC-[0-9a-f]{24}",key) and not old:
            issues.append("다른 프로젝트의 출력 ID 또는 없는 원본 · 신규로만 추가 가능")
        if not base and not old and any(r["title"]==patch.get("title") for r in rows.values()):
            issues.append("동일 제목 존재 · 별도 신규 결정")
        changes=[]
        for field,value in patch.items():
            before=(old or {}).get(field,[] if field=="task_ids" else "")
            error=""
            if field=="protected":
                continue
            if field=="task_ids":
                bad=[c for c in value if len(codes.get(c,[]))!=1]
                if bad:
                    error="미등록 또는 모호한 ID · "+", ".join(bad)
                before=[names[t] for t in before]
                if set(before)==set(value) and not error:
                    continue
            if field=="status" and (value not in ("검토 중","채택","기각","보류","대체됨") or (value=="대체됨" and not (old or {}).get("successor"))):
                error="대체됨은 관계로만 설정됩니다. 상태를 확인하세요."
            if field in ("title","body") and not value.strip():
                error="필수 입력"
            if field=="replaces":
                prior=rows.get(resolve(value))
                if prior and prior["successor"]==uid:
                    before=value
                elif not prior or prior["id"]==uid or prior["archived_at"] or prior["successor"]:
                    error="현재 프로젝트의 활성 이전 결정 ID 필요"
            if value!=before or error:
                changes.append(dict(field=field,label=(PROFILE if base else FIELDS)[field],before=before,after=value,error=error))
        protected="protected" in patch or (old and (old.get("archived_at") or old.get("successor")))
        missing=not old and not all(patch.get(k,"").strip() for k in ("title","body"))
        if missing:
            issues.append("신규 결정은 제목과 결정 내용 필수")
        status=("변경 없음" if not changes and old else "제외" if protected else "충돌" if missing or any(c["error"] for c in changes) else "변경" if old else "신규")
        plan.append(dict(key=key,title=patch.get("title",(old or {}).get("title","기본 정보")),status=status,issues=issues,changes=changes))
    if "accept" not in body:
        return dict(token=token,items=plan)
    ensure(token==body.get("token"),"데이터 또는 문서 변경 · 다시 미리보세요.")
    approved=body["accept"]
    ensure(approved and set(approved)<=set(doc),"적용 대상을 확인하세요.")
    for item in plan:
        key=item["key"]
        if key not in approved:
            continue
        fields=approved[key]
        allowed={c["field"] for c in item["changes"] if not c["error"]}
        ensure(item["status"]!="제외" and fields and set(fields)<=allowed,"승인 필드를 다시 확인하세요.")
        patch={k:doc[key][k] for k in fields}
        if key==BASE:
            form=Profile(**(data["profile"]|patch))
            db.execute("INSERT OR REPLACE INTO profiles VALUES(?,?,?)",(pid,form.revision+1,form.model_dump_json(exclude={"revision"})))
            continue
        uid=resolve(key)
        old=rows.get(uid,{})
        if "task_ids" in patch:
            patch["task_ids"]=[codes[c][0] for c in patch["task_ids"]]
        if "replaces" in patch:
            patch["replaces"]=resolve(patch["replaces"])
            ensure(patch["replaces"] not in targets or targets[patch["replaces"]] not in approved,"대체 대상의 동시 변경은 분리하세요.")
        ensure(old or {"title","body"}<=set(fields),"신규 결정의 제목과 내용을 승인하세요.")
        if not old:
            ensure(not db.execute("SELECT 1 FROM decisions WHERE id=?",(uid,)).fetchone(),"식별자 충돌")
        save(db,pid,Decision(**(old|patch)),now(),new_id=uid)
    return True
