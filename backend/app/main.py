"""API do Sistema Hospitalar — Prontuário Eletrônico & Assistente Clínico de Escuta Ativa."""

import asyncio
import logging
import os
import tempfile
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config, db, llm, stt

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init()
    asyncio.get_running_loop().run_in_executor(None, stt.warmup)
    yield


app = FastAPI(title="Sistema Hospitalar — Prontuário Eletrônico IA", lifespan=lifespan)


# ==================== DEPENDÊNCIAS DE SEGURANÇA (RBAC) ====================

def _ip_cliente(request: Request) -> str:
    return request.headers.get("Cf-Connecting-Ip") or (request.client.host if request.client else "")


def _extrair_bearer(request: Request) -> str:
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


def usuario_atual(request: Request) -> dict:
    token = _extrair_bearer(request)
    user = db.obter_usuario_por_token(token)
    if user is None:
        raise HTTPException(status_code=401, detail="Sessão expirada ou não autenticada.")
    return user


def exigir_admin(user: dict = Depends(usuario_atual)) -> dict:
    if user.get("perfil") != "admin":
        raise HTTPException(status_code=403, detail="Acesso restrito ao perfil Administrador.")
    return user


def exigir_permissao(chave: str):
    def _dep(user: dict = Depends(usuario_atual)) -> dict:
        if user.get("perfil") == "admin":
            return user
        if not user.get("permissoes", {}).get(chave, False):
            raise HTTPException(
                status_code=403,
                detail=f"Seu usuário não possui a permissão '{chave}'. Solicite liberação ao Administrador.",
            )
        return user

    return _dep


# ==================== MODELOS DE REQUISIÇÃO ====================

class LoginRequest(BaseModel):
    username: str
    senha: str


class AlterarSenhaRequest(BaseModel):
    senha_atual: str
    nova_senha: str


class CriarUsuarioRequest(BaseModel):
    username: str
    senha: str
    nome: str
    perfil: str = "medico"
    crm: str = ""
    especialidade: str = ""
    permissoes: dict = Field(default_factory=dict)


class AtualizarUsuarioRequest(BaseModel):
    nome: str
    perfil: str = "medico"
    crm: str = ""
    especialidade: str = ""
    ativo: bool = True
    permissoes: dict = Field(default_factory=dict)


class RedefinirSenhaRequest(BaseModel):
    nova_senha: str


class PacientePayload(BaseModel):
    nome: str
    data_nascimento: str = ""
    sexo: str = ""
    cpf: str = ""
    telefone: str = ""
    convenio: str = "Particular"
    alergias: str = ""
    antecedentes: str = ""
    medicamentos_continuos: str = ""


class SoapRequest(BaseModel):
    transcricao: str
    paciente_id: int | None = None


class SalvarConsultaRequest(BaseModel):
    paciente_id: int
    tipo_atendimento: str = "Consulta Ambulatorial"
    transcricao: str
    prontuario: dict


# ==================== ROTAS PÚBLICAS & AUTENTICAÇÃO ====================

@app.get("/api/public/info")
async def public_info():
    cfg = db.obter_configuracoes()
    ollama_st = await llm.status()
    return {
        "nome_instituicao": cfg["nome_instituicao"],
        "subtitulo_instituicao": cfg["subtitulo_instituicao"],
        "cnes": cfg["cnes"],
        "mostrar_dica_login": cfg.get("mostrar_dica_login", "true").lower() == "true",
        "whisper": stt.model_info(),
        "ollama": {
            "online": ollama_st["online"],
            "modelo": ollama_st["modelo"],
            "modelo_disponivel": ollama_st.get("modelo_disponivel", False),
        },
    }


@app.get("/api/health")
async def health():
    ollama_st = await llm.status()
    return {
        "whisper": stt.model_info(),
        "ollama": ollama_st,
    }


@app.post("/api/auth/login")
async def login(req: LoginRequest, request: Request):
    ip = _ip_cliente(request)
    try:
        res = db.autenticar(req.username, req.senha, ip)
    except db.AcessoNegadoError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if res is None:
        raise HTTPException(status_code=401, detail="Usuário ou senha incorretos.")
    token, user = res
    cfg = db.obter_configuracoes()
    return {
        "token": token,
        "usuario": user,
        "instituicao": {
            "nome_instituicao": cfg["nome_instituicao"],
            "subtitulo_instituicao": cfg["subtitulo_instituicao"],
            "cnes": cfg["cnes"],
        },
    }


@app.post("/api/auth/logout")
async def logout(request: Request, user: dict = Depends(usuario_atual)):
    db.encerrar_sessao(_extrair_bearer(request))
    db.registrar_auditoria(user["id"], user["nome"], "LOGOUT", "", _ip_cliente(request))
    return {"ok": True}


@app.get("/api/auth/me")
async def me(user: dict = Depends(usuario_atual)):
    cfg = db.obter_configuracoes()
    return {
        "usuario": user,
        "instituicao": {
            "nome_instituicao": cfg["nome_instituicao"],
            "subtitulo_instituicao": cfg["subtitulo_instituicao"],
            "cnes": cfg["cnes"],
        },
    }


@app.post("/api/auth/alterar-senha")
async def alterar_senha(req: AlterarSenhaRequest, request: Request, user: dict = Depends(usuario_atual)):
    if len(req.nova_senha) < 4:
        raise HTTPException(status_code=400, detail="A nova senha deve ter pelo menos 4 caracteres.")
    try:
        db.alterar_propria_senha(user["id"], req.senha_atual, req.nova_senha)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.registrar_auditoria(user["id"], user["nome"], "SENHA_ALTERADA", "Próprio usuário", _ip_cliente(request))
    return {"ok": True}


# ==================== RESUMO & CARTEIRA EXCLUSIVA DE PACIENTES ====================

@app.get("/api/resumo")
async def resumo(user: dict = Depends(usuario_atual)):
    return db.resumo_medico(user["id"])


@app.get("/api/pacientes")
async def listar_pacientes(q: str = "", user: dict = Depends(usuario_atual)):
    return db.listar_pacientes_do_medico(user["id"], q)


@app.post("/api/pacientes")
async def criar_paciente(
    req: PacientePayload,
    request: Request,
    user: dict = Depends(exigir_permissao("gerenciar_pacientes")),
):
    try:
        pac = db.criar_paciente(user["id"], req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.registrar_auditoria(user["id"], user["nome"], "PACIENTE_CRIADO", f"Prontuário {pac['codigo_prontuario']}", _ip_cliente(request))
    return pac


@app.get("/api/pacientes/{paciente_id}")
async def obter_paciente(paciente_id: int, request: Request, user: dict = Depends(usuario_atual)):
    try:
        return db.obter_paciente_do_medico(paciente_id, user["id"])
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except db.AcessoNegadoError as exc:
        db.registrar_auditoria(
            user["id"], user["nome"], "ACESSO_NEGADO_LGPD",
            f"Tentativa de acesso ao paciente ID {paciente_id} de outro médico", _ip_cliente(request),
        )
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@app.put("/api/pacientes/{paciente_id}")
async def atualizar_paciente(
    paciente_id: int,
    req: PacientePayload,
    request: Request,
    user: dict = Depends(exigir_permissao("gerenciar_pacientes")),
):
    try:
        pac = db.atualizar_paciente(paciente_id, user["id"], req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except db.AcessoNegadoError as exc:
        db.registrar_auditoria(user["id"], user["nome"], "ACESSO_NEGADO_LGPD", f"Edição paciente ID {paciente_id}", _ip_cliente(request))
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    db.registrar_auditoria(user["id"], user["nome"], "PACIENTE_ATUALIZADO", f"Prontuário {pac['codigo_prontuario']}", _ip_cliente(request))
    return pac


@app.delete("/api/pacientes/{paciente_id}")
async def remover_paciente(
    paciente_id: int,
    request: Request,
    user: dict = Depends(exigir_permissao("excluir_registros")),
):
    try:
        db.excluir_paciente(paciente_id, user["id"])
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except db.AcessoNegadoError as exc:
        db.registrar_auditoria(user["id"], user["nome"], "ACESSO_NEGADO_LGPD", f"Exclusão paciente ID {paciente_id}", _ip_cliente(request))
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    db.registrar_auditoria(user["id"], user["nome"], "PACIENTE_EXCLUIDO", f"ID {paciente_id}", _ip_cliente(request))
    return {"ok": True}


# ==================== IA LOCAL & PRONTUÁRIOS SOAP ====================

@app.post("/api/transcrever")
async def transcrever(
    request: Request,
    audio: UploadFile = File(...),
    user: dict = Depends(exigir_permissao("usar_ia_voz")),
):
    suffix = os.path.splitext(audio.filename or "")[1] or ".webm"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(await audio.read())
        path = tmp.name
    try:
        res = await asyncio.get_running_loop().run_in_executor(None, stt.transcribe, path)
        db.registrar_auditoria(
            user["id"], user["nome"], "IA_TRANSCRICAO",
            f"Áudio {res['duracao_audio_s']}s em {res['tempo_processamento_s']}s", _ip_cliente(request),
        )
        return res
    except Exception as exc:  # noqa: BLE001
        log.exception("Erro na transcrição")
        raise HTTPException(status_code=500, detail=f"Erro na transcrição: {exc}") from exc
    finally:
        os.unlink(path)


@app.post("/api/soap")
async def soap(
    req: SoapRequest,
    request: Request,
    user: dict = Depends(exigir_permissao("usar_ia_soap")),
):
    if len(req.transcricao.strip()) < 20:
        raise HTTPException(status_code=400, detail="Transcrição muito curta para gerar um prontuário.")

    try:
        res = await llm.gerar_soap(req.transcricao)
        db.registrar_auditoria(
            user["id"], user["nome"], "IA_SOAP_GERADO",
            f"Modelo {res['metricas']['modelo']} em {res['metricas']['tempo_processamento_s']}s", _ip_cliente(request),
        )
        return res
    except llm.LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/consultas")
async def salvar_consulta(req: SalvarConsultaRequest, request: Request, user: dict = Depends(usuario_atual)):
    try:
        cid = db.salvar_consulta(
            medico_id=user["id"],
            paciente_id=req.paciente_id,
            tipo_atendimento=req.tipo_atendimento,
            transcricao=req.transcricao,
            prontuario=req.prontuario,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except db.AcessoNegadoError as exc:
        db.registrar_auditoria(user["id"], user["nome"], "ACESSO_NEGADO_LGPD", f"Salvar consulta paciente {req.paciente_id}", _ip_cliente(request))
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    db.registrar_auditoria(user["id"], user["nome"], "PRONTUARIO_SALVO", f"Atendimento #{cid}", _ip_cliente(request))
    return {"id": cid}


@app.get("/api/consultas")
async def listar_consultas(paciente_id: int | None = None, user: dict = Depends(usuario_atual)):
    try:
        return db.listar_consultas_do_medico(user["id"], paciente_id)
    except (KeyError, db.AcessoNegadoError) as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@app.get("/api/consultas/{consulta_id}")
async def obter_consulta(consulta_id: int, request: Request, user: dict = Depends(usuario_atual)):
    try:
        return db.obter_consulta_do_medico(consulta_id, user["id"])
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except db.AcessoNegadoError as exc:
        db.registrar_auditoria(user["id"], user["nome"], "ACESSO_NEGADO_LGPD", f"Consulta ID {consulta_id}", _ip_cliente(request))
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@app.delete("/api/consultas/{consulta_id}")
async def remover_consulta(
    consulta_id: int,
    request: Request,
    user: dict = Depends(exigir_permissao("excluir_registros")),
):
    try:
        db.excluir_consulta(consulta_id, user["id"])
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except db.AcessoNegadoError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    db.registrar_auditoria(user["id"], user["nome"], "PRONTUARIO_EXCLUIDO", f"Atendimento #{consulta_id}", _ip_cliente(request))
    return {"ok": True}


# ==================== PAINEL DO ADMINISTRADOR ====================

@app.get("/api/admin/usuarios")
async def admin_listar_usuarios(_: dict = Depends(exigir_admin)):
    return db.listar_usuarios_com_estatisticas()


@app.post("/api/admin/usuarios")
async def admin_criar_usuario(req: CriarUsuarioRequest, request: Request, admin: dict = Depends(exigir_admin)):
    try:
        novo = db.criar_usuario(
            username=req.username,
            senha=req.senha,
            nome=req.nome,
            perfil=req.perfil,
            crm=req.crm,
            especialidade=req.especialidade,
            permissoes=req.permissoes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.registrar_auditoria(
        admin["id"], admin["nome"], "ADMIN_USUARIO_CRIADO",
        f"{novo['nome']} ({novo['username']} / {novo['perfil']})", _ip_cliente(request),
    )
    return novo


@app.put("/api/admin/usuarios/{usuario_id}")
async def admin_atualizar_usuario(
    usuario_id: int,
    req: AtualizarUsuarioRequest,
    request: Request,
    admin: dict = Depends(exigir_admin),
):
    try:
        atualizado = db.atualizar_usuario(
            usuario_id=usuario_id,
            nome=req.nome,
            perfil=req.perfil,
            crm=req.crm,
            especialidade=req.especialidade,
            ativo=req.ativo,
            permissoes=req.permissoes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    db.registrar_auditoria(
        admin["id"], admin["nome"], "ADMIN_USUARIO_ATUALIZADO",
        f"{atualizado['nome']} (ativo={atualizado['ativo']})", _ip_cliente(request),
    )
    return atualizado


@app.post("/api/admin/usuarios/{usuario_id}/senha")
async def admin_redefinir_senha(
    usuario_id: int,
    req: RedefinirSenhaRequest,
    request: Request,
    admin: dict = Depends(exigir_admin),
):
    try:
        db.redefinir_senha_usuario(usuario_id, req.nova_senha)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    db.registrar_auditoria(
        admin["id"], admin["nome"], "ADMIN_SENHA_REDEFINIDA",
        f"Usuário ID {usuario_id}", _ip_cliente(request),
    )
    return {"ok": True}


@app.get("/api/admin/configuracoes")
async def admin_obter_configuracoes(_: dict = Depends(exigir_admin)):
    return {
        "configuracoes": db.obter_configuracoes(),
        "modelos_ollama": await llm.listar_modelos(),
        "whisper": stt.model_info(),
    }


@app.put("/api/admin/configuracoes")
async def admin_salvar_configuracoes(novas: dict[str, str], request: Request, admin: dict = Depends(exigir_admin)):
    atualizadas = db.salvar_configuracoes(novas)
    db.registrar_auditoria(
        admin["id"], admin["nome"], "ADMIN_CONFIG_ALTERADA",
        ", ".join(sorted(novas.keys())), _ip_cliente(request),
    )
    return atualizadas


@app.get("/api/admin/auditoria")
async def admin_listar_auditoria(_: dict = Depends(exigir_admin)):
    return db.listar_auditoria(100)


# ==================== FRONTEND HOSPITALAR ====================

@app.get("/")
async def index():
    return FileResponse(config.STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")
