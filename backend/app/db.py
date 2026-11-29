"""Camada de banco de dados SQLite do Sistema Hospitalar (PEP + Controle de Acesso)."""

import json
import sqlite3
from datetime import datetime, timedelta

from . import config
from .security import hash_senha, novo_token_sessao, verificar_senha

PERMISSOES_PADRAO_MEDICO = {
    "usar_ia_voz": True,
    "usar_ia_soap": True,
    "gerenciar_pacientes": True,
    "excluir_registros": False,
    "exportar_prontuario": True,
}

PERMISSOES_ADMIN = {
    "usar_ia_voz": True,
    "usar_ia_soap": True,
    "gerenciar_pacientes": True,
    "excluir_registros": True,
    "exportar_prontuario": True,
}

CONFIG_PADRAO = {
    "nome_instituicao": "FOCODOC",
    "subtitulo_instituicao": "Automação Inteligente de Prontuários Eletrônicos",
    "cnes": "Plataforma Clínica IA",
    "ollama_model": config.OLLAMA_MODEL,
    "ollama_temperature": "0.2",
    "habilitar_sugestoes_ia": "true",
    "duracao_sessao_horas": "12",
    "mostrar_dica_login": "false",
}


class AcessoNegadoError(PermissionError):
    pass


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _conn() -> sqlite3.Connection:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init() -> None:
    with _conn() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS usuarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                senha_hash TEXT NOT NULL,
                nome TEXT NOT NULL,
                perfil TEXT NOT NULL DEFAULT 'medico',
                crm TEXT NOT NULL DEFAULT '',
                especialidade TEXT NOT NULL DEFAULT '',
                ativo INTEGER NOT NULL DEFAULT 1,
                permissoes TEXT NOT NULL,
                criado_em TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessoes (
                token TEXT PRIMARY KEY,
                usuario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
                criado_em TEXT NOT NULL,
                expira_em TEXT NOT NULL,
                ip TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS pacientes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                medico_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE RESTRICT,
                codigo_prontuario TEXT NOT NULL UNIQUE,
                nome TEXT NOT NULL,
                data_nascimento TEXT NOT NULL DEFAULT '',
                sexo TEXT NOT NULL DEFAULT '',
                cpf TEXT NOT NULL DEFAULT '',
                telefone TEXT NOT NULL DEFAULT '',
                convenio TEXT NOT NULL DEFAULT 'Particular',
                alergias TEXT NOT NULL DEFAULT '',
                antecedentes TEXT NOT NULL DEFAULT '',
                medicamentos_continuos TEXT NOT NULL DEFAULT '',
                criado_em TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_pacientes_medico ON pacientes(medico_id);

            CREATE TABLE IF NOT EXISTS consultas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                paciente_id INTEGER NOT NULL REFERENCES pacientes(id) ON DELETE CASCADE,
                medico_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE RESTRICT,
                criado_em TEXT NOT NULL,
                tipo_atendimento TEXT NOT NULL DEFAULT 'Consulta Ambulatorial',
                transcricao TEXT NOT NULL,
                prontuario TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_consultas_medico ON consultas(medico_id);
            CREATE INDEX IF NOT EXISTS idx_consultas_paciente ON consultas(paciente_id);

            CREATE TABLE IF NOT EXISTS configuracoes (
                chave TEXT PRIMARY KEY,
                valor TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS auditoria (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                criado_em TEXT NOT NULL,
                usuario_id INTEGER,
                usuario_nome TEXT NOT NULL DEFAULT '',
                acao TEXT NOT NULL,
                detalhe TEXT NOT NULL DEFAULT '',
                ip TEXT NOT NULL DEFAULT ''
            );
            """
        )

        for k, v in CONFIG_PADRAO.items():
            c.execute("INSERT OR IGNORE INTO configuracoes (chave, valor) VALUES (?, ?)", (k, v))

        total_users = c.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]
        if total_users == 0:
            _popular_dados_iniciais(c)


def _popular_dados_iniciais(c: sqlite3.Connection) -> None:
    agora = _agora()

    # 1. Usuário Admin solicitado (login: admin / senha: admin)
    c.execute(
        """INSERT INTO usuarios (username, senha_hash, nome, perfil, crm, especialidade, ativo, permissoes, criado_em)
           VALUES (?, ?, ?, 'admin', ?, ?, 1, ?, ?)""",
        ("admin", hash_senha("admin"), "Administrador do Sistema", "ADM", "Gestão da Plataforma",
         json.dumps(PERMISSOES_ADMIN), agora),
    )

    # 2. Dr. Paulo Rosa
    cur_paulo = c.execute(
        """INSERT INTO usuarios (username, senha_hash, nome, perfil, crm, especialidade, ativo, permissoes, criado_em)
           VALUES (?, ?, ?, 'medico', ?, ?, 1, ?, ?)""",
        ("paulo", hash_senha("123456"), "Dr. Paulo Rosa", "CRM-SP 145820", "Clínica Médica",
         json.dumps({**PERMISSOES_PADRAO_MEDICO, "excluir_registros": True}), agora),
    )
    paulo_id = cur_paulo.lastrowid

    # 3. Dr. Marcelo
    cur_marcelo = c.execute(
        """INSERT INTO usuarios (username, senha_hash, nome, perfil, crm, especialidade, ativo, permissoes, criado_em)
           VALUES (?, ?, ?, 'medico', ?, ?, 1, ?, ?)""",
        ("marcelo", hash_senha("123456"), "Dr. Marcelo Almeida", "CRM-SP 198432", "Cardiologia",
         json.dumps(PERMISSOES_PADRAO_MEDICO), agora),
    )
    marcelo_id = cur_marcelo.lastrowid

    # Pacientes exclusivos do Dr. Paulo Rosa
    p1 = c.execute(
        """INSERT INTO pacientes (medico_id, codigo_prontuario, nome, data_nascimento, sexo, cpf, telefone,
           convenio, alergias, antecedentes, medicamentos_continuos, criado_em)
           VALUES (?, 'PEP-2026-0001', 'João Carlos Mendes', '1968-04-12', 'Masculino', '184.520.938-10',
           '(11) 98741-2209', 'SUS / UBS Central', 'Dipirona', 'Hipertensão arterial há 5 anos; ex-tabagista (parou há 2 anos); dislipidemia.',
           'Losartana 50 mg 1x pela manhã', ?)""",
        (paulo_id, agora),
    ).lastrowid

    c.execute(
        """INSERT INTO pacientes (medico_id, codigo_prontuario, nome, data_nascimento, sexo, cpf, telefone,
           convenio, alergias, antecedentes, medicamentos_continuos, criado_em)
           VALUES (?, 'PEP-2026-0002', 'Helena Batista Oliveira', '1984-09-23', 'Feminino', '309.441.872-55',
           '(11) 99125-6630', 'Unimed Nacional', 'Penicilina, Amoxicilina', 'Asma leve intermitente; rinite alérgica.',
           'Budesonida spray nasal se necessário', ?)""",
        (paulo_id, agora),
    )

    # Pacientes exclusivos do Dr. Marcelo
    p3 = c.execute(
        """INSERT INTO pacientes (medico_id, codigo_prontuario, nome, data_nascimento, sexo, cpf, telefone,
           convenio, alergias, antecedentes, medicamentos_continuos, criado_em)
           VALUES (?, 'PEP-2026-0003', 'Roberto Nascimento Silva', '1959-11-05', 'Masculino', '092.318.654-02',
           '(11) 97650-1184', 'Bradesco Saúde', 'AAS (Ácido Acetilsalicílico)', 'Fibrilação atrial paroxística; Diabetes Mellitus tipo 2.',
           'Apixabana 5 mg 12/12h; Metformina XR 500 mg no jantar', ?)""",
        (marcelo_id, agora),
    ).lastrowid

    c.execute(
        """INSERT INTO pacientes (medico_id, codigo_prontuario, nome, data_nascimento, sexo, cpf, telefone,
           convenio, alergias, antecedentes, medicamentos_continuos, criado_em)
           VALUES (?, 'PEP-2026-0004', 'Cláudia Ferreira Gomes', '1975-02-19', 'Feminino', '275.890.114-30',
           '(11) 98412-9077', 'SulAmérica', 'Nenhuma conhecida', 'Hipotireoidismo controlado; enxaqueca episódica.',
           'Levotiroxina 75 mcg em jejum', ?)""",
        (marcelo_id, agora),
    )

    # Consulta inicial de demonstração para cada médico
    soap_joao = {
        "soap": {
            "subjetivo": {
                "queixa_principal": "Cefaleia occipital há 3 semanas associada a tontura postural.",
                "historia_doenca_atual": "Refere cefaleia matinal em região occipital há 3 semanas, com episódios de tontura ao levantar e turvação visual quando a dor é intensa. Relata uso irregular de losartana. Nega dor torácica e dispneia.",
                "antecedentes": "HAS há 5 anos; dislipidemia prévia sem medicação; ex-tabagista (20 anos, cessou há 2 anos).",
                "medicamentos_em_uso": ["Losartana 50 mg pela manhã"],
                "alergias": ["Dipirona"],
            },
            "objetivo": {
                "sinais_vitais": "PA 168x102 mmHg | FC 84 bpm",
                "exame_fisico": "Ausculta cardíaca e pulmonar sem alterações; membros inferiores sem edema.",
                "exames_complementares": "Não informado",
            },
            "avaliacao": {
                "hipoteses_diagnosticas": ["Hipertensão arterial sistêmica descompensada"],
                "raciocinio_clinico": "Níveis pressóricos elevados associados a baixa adesão medicamentosa e cefaleia matinal, exigindo ajuste anti-hipertensivo e rastreio de lesão de órgão-alvo.",
            },
            "plano": {
                "prescricoes": ["Losartana 50 mg de 12/12h", "Hidroclorotiazida 25 mg 1x pela manhã"],
                "exames_solicitados": ["Creatinina", "Potássio", "Glicemia de jejum", "Perfil lipídico", "Eletrocardiograma"],
                "orientacoes": "Restrição de sódio, manter diário residencial de PA e procurar pronto-socorro se dor torácica ou piora visual importante.",
                "encaminhamentos": "Não informado",
                "retorno": "30 dias com resultados de exames e mapa residencial de PA.",
            },
        },
        "sugestoes_ia": {
            "diagnosticos_diferenciais": ["Hipertensão arterial secundária", "Retinopatia hipertensiva"],
            "exames_sugeridos": ["Fundoscopia (exame de fundo de olho)", "Relação albumina/creatinina urinária"],
            "sinais_de_alarme": ["Dor torácica aguda", "Déficit neurológico focal", "Escotomas ou perda visual súbita"],
            "perguntas_nao_feitas": ["Histórico familiar de eventos cardiovasculares precoces?"],
            "observacoes": "Monitorar potássio sérico após introdução de tiazídico.",
        },
        "metricas": {"modelo": "qwen3:8b", "tempo_processamento_s": 14.2, "tokens_saida": 612},
    }
    c.execute(
        """INSERT INTO consultas (paciente_id, medico_id, criado_em, tipo_atendimento, transcricao, prontuario)
           VALUES (?, ?, ?, 'Retorno Ambulatorial', ?, ?)""",
        (p1, paulo_id, agora, "Consulta de acompanhamento de hipertensão arterial de João Carlos Mendes.", json.dumps(soap_joao, ensure_ascii=False)),
    )

    soap_roberto = {
        "soap": {
            "subjetivo": {
                "queixa_principal": "Reavaliação cardiológica de rotina e palpitações esporádicas.",
                "historia_doenca_atual": "Paciente refere palpitações breves 1x na última quinzena, autolimitadas, sem síncope, dispneia ou precordialgia. Boa adesão à anticoagulação.",
                "antecedentes": "Fibrilação atrial paroxística e DM2.",
                "medicamentos_em_uso": ["Apixabana 5 mg 12/12h", "Metformina XR 500 mg/dia"],
                "alergias": ["AAS (Ácido Acetilsalicílico)"],
            },
            "objetivo": {
                "sinais_vitais": "PA 126x78 mmHg | FC 72 bpm rítmico | SpO2 98%",
                "exame_fisico": "Bulhas rítmicas normofonéticas sem sopros; pulmões limpos; sem estase jugular.",
                "exames_complementares": "HbA1c trazida: 6,8% | Creatinina: 0,95 mg/dL",
            },
            "avaliacao": {
                "hipoteses_diagnosticas": ["Fibrilação atrial paroxística compensada", "Diabetes Mellitus tipo 2 controlado"],
                "raciocinio_clinico": "Quadro estável sob anticoagulação plena, com episódios arrítmicos raros a investigar com Holter.",
            },
            "plano": {
                "prescricoes": ["Manter Apixabana 5 mg 12/12h", "Manter Metformina XR 500 mg no jantar"],
                "exames_solicitados": ["Holter 24 horas", "Ecocardiograma transtorácico"],
                "orientacoes": "Evitar excesso de cafeína; procurar emergência caso palpitações persistam por mais de 30 minutos ou haja tontura/dor torácica.",
                "encaminhamentos": "Não informado",
                "retorno": "60 dias com Holter e Ecocardiograma.",
            },
        },
        "sugestoes_ia": {
            "diagnosticos_diferenciais": ["Extrassístoles supraventriculares", "Disfunção tireoidiana associada"],
            "exames_sugeridos": ["TSH e T4 livre"],
            "sinais_de_alarme": ["Síncope", "Sinais de sangramento ativo (uso de anticoagulante)"],
            "perguntas_nao_feitas": ["Houve algum episódio de gengivorragia ou equimoses recentes?"],
            "observacoes": "Evitar AINEs devido à alergia a AAS e risco hemorrágico somado à apixabana.",
        },
        "metricas": {"modelo": "qwen3:8b", "tempo_processamento_s": 13.8, "tokens_saida": 590},
    }
    c.execute(
        """INSERT INTO consultas (paciente_id, medico_id, criado_em, tipo_atendimento, transcricao, prontuario)
           VALUES (?, ?, ?, 'Consulta Cardiológica', ?, ?)""",
        (p3, marcelo_id, agora, "Reavaliação cardiológica de rotina de Roberto Nascimento Silva.", json.dumps(soap_roberto, ensure_ascii=False)),
    )


# ==================== AUDITORIA & CONFIGURAÇÕES ====================

def registrar_auditoria(usuario_id: int | None, usuario_nome: str, acao: str, detalhe: str = "", ip: str = "") -> None:
    with _conn() as c:
        c.execute(
            "INSERT INTO auditoria (criado_em, usuario_id, usuario_nome, acao, detalhe, ip) VALUES (?, ?, ?, ?, ?, ?)",
            (_agora(), usuario_id, usuario_nome, acao, detalhe, ip),
        )


def listar_auditoria(limite: int = 80) -> list[dict]:
    with _conn() as c:
        rows = c.execute("SELECT * FROM auditoria ORDER BY id DESC LIMIT ?", (limite,)).fetchall()
    return [dict(r) for r in rows]


def obter_configuracoes() -> dict[str, str]:
    with _conn() as c:
        rows = c.execute("SELECT chave, valor FROM configuracoes").fetchall()
    cfg = dict(CONFIG_PADRAO)
    cfg.update({r["chave"]: r["valor"] for r in rows})
    return cfg


def salvar_configuracoes(novas: dict[str, str]) -> dict[str, str]:
    with _conn() as c:
        for k, v in novas.items():
            if k in CONFIG_PADRAO:
                c.execute(
                    "INSERT INTO configuracoes (chave, valor) VALUES (?, ?) ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor",
                    (k, str(v)),
                )
    return obter_configuracoes()


# ==================== AUTENTICAÇÃO & USUÁRIOS ====================

def _serializar_usuario(row: sqlite3.Row) -> dict:
    d = dict(row)
    d.pop("senha_hash", None)
    d["ativo"] = bool(d["ativo"])
    perms = json.loads(d["permissoes"]) if isinstance(d["permissoes"], str) else d["permissoes"]
    base = PERMISSOES_ADMIN if d["perfil"] == "admin" else PERMISSOES_PADRAO_MEDICO
    d["permissoes"] = {**base, **perms}
    return d


def autenticar(username: str, senha: str, ip: str = "") -> tuple[str, dict] | None:
    with _conn() as c:
        row = c.execute("SELECT * FROM usuarios WHERE username = ?", (username.strip(),)).fetchone()
        if row is None or not verificar_senha(senha, row["senha_hash"]):
            registrar_auditoria(None, username.strip() or "desconhecido", "LOGIN_FALHA", "Credenciais inválidas", ip)
            return None
        if not row["ativo"]:
            registrar_auditoria(row["id"], row["nome"], "LOGIN_BLOQUEADO", "Usuário inativo", ip)
            raise AcessoNegadoError("Este usuário está desativado. Contate o Administrador.")

        cfg = obter_configuracoes()
        horas = max(1, int(cfg.get("duracao_sessao_horas", "12") or 12))
        expira = (datetime.now() + timedelta(hours=horas)).isoformat(timespec="seconds")
        token = novo_token_sessao()
        c.execute(
            "INSERT INTO sessoes (token, usuario_id, criado_em, expira_em, ip) VALUES (?, ?, ?, ?, ?)",
            (token, row["id"], _agora(), expira, ip),
        )
        user = _serializar_usuario(row)
    registrar_auditoria(user["id"], user["nome"], "LOGIN_SUCESSO", f"Perfil: {user['perfil']}", ip)
    return token, user


def obter_usuario_por_token(token: str) -> dict | None:
    if not token:
        return None
    agora = _agora()
    with _conn() as c:
        row = c.execute(
            """SELECT u.*, s.expira_em FROM sessoes s
               JOIN usuarios u ON u.id = s.usuario_id
               WHERE s.token = ?""",
            (token,),
        ).fetchone()
        if row is None:
            return None
        if row["expira_em"] < agora or not row["ativo"]:
            c.execute("DELETE FROM sessoes WHERE token = ?", (token,))
            return None
        return _serializar_usuario(row)


def encerrar_sessao(token: str) -> None:
    with _conn() as c:
        c.execute("DELETE FROM sessoes WHERE token = ?", (token,))


def alterar_propria_senha(usuario_id: int, senha_atual: str, nova_senha: str) -> None:
    with _conn() as c:
        row = c.execute("SELECT senha_hash FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
        if row is None or not verificar_senha(senha_atual, row["senha_hash"]):
            raise ValueError("A senha atual está incorreta.")
        c.execute("UPDATE usuarios SET senha_hash = ? WHERE id = ?", (hash_senha(nova_senha), usuario_id))


def listar_usuarios_com_estatisticas() -> list[dict]:
    """Lista usuários e contagens operacionais (sem expor dados clínicos sigilosos dos pacientes)."""
    with _conn() as c:
        rows = c.execute(
            """SELECT u.*,
                      (SELECT COUNT(*) FROM pacientes p WHERE p.medico_id = u.id) AS total_pacientes,
                      (SELECT COUNT(*) FROM consultas cs WHERE cs.medico_id = u.id) AS total_consultas
               FROM usuarios u
               ORDER BY CASE WHEN u.perfil = 'admin' THEN 0 ELSE 1 END, u.nome"""
        ).fetchall()
    out = []
    for r in rows:
        u = _serializar_usuario(r)
        u["total_pacientes"] = r["total_pacientes"]
        u["total_consultas"] = r["total_consultas"]
        out.append(u)
    return out


def criar_usuario(
    username: str,
    senha: str,
    nome: str,
    perfil: str,
    crm: str,
    especialidade: str,
    permissoes: dict,
) -> dict:
    username = username.strip()
    if not username or len(username) < 3:
        raise ValueError("O login deve ter pelo menos 3 caracteres.")
    if len(senha) < 4:
        raise ValueError("A senha deve ter pelo menos 4 caracteres.")
    if perfil not in ("admin", "medico"):
        raise ValueError("Perfil inválido.")

    base = PERMISSOES_ADMIN if perfil == "admin" else PERMISSOES_PADRAO_MEDICO
    perms_limpas = {k: bool(permissoes.get(k, base[k])) for k in base}

    with _conn() as c:
        existe = c.execute("SELECT 1 FROM usuarios WHERE username = ?", (username,)).fetchone()
        if existe:
            raise ValueError(f"Já existe um usuário com o login '{username}'.")
        cur = c.execute(
            """INSERT INTO usuarios (username, senha_hash, nome, perfil, crm, especialidade, ativo, permissoes, criado_em)
               VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)""",
            (username, hash_senha(senha), nome.strip(), perfil, crm.strip(), especialidade.strip(),
             json.dumps(perms_limpas), _agora()),
        )
        row = c.execute("SELECT * FROM usuarios WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _serializar_usuario(row)


def atualizar_usuario(
    usuario_id: int,
    nome: str,
    perfil: str,
    crm: str,
    especialidade: str,
    ativo: bool,
    permissoes: dict,
) -> dict:
    if perfil not in ("admin", "medico"):
        raise ValueError("Perfil inválido.")
    base = PERMISSOES_ADMIN if perfil == "admin" else PERMISSOES_PADRAO_MEDICO
    perms_limpas = {k: bool(permissoes.get(k, base[k])) for k in base}

    with _conn() as c:
        row = c.execute("SELECT * FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
        if row is None:
            raise KeyError("Usuário não encontrado.")
        if row["username"].lower() == "admin" and (not ativo or perfil != "admin"):
            raise ValueError("O usuário principal 'admin' não pode ser desativado nem perder o perfil de administrador.")

        c.execute(
            """UPDATE usuarios
               SET nome = ?, perfil = ?, crm = ?, especialidade = ?, ativo = ?, permissoes = ?
               WHERE id = ?""",
            (nome.strip(), perfil, crm.strip(), especialidade.strip(), int(ativo), json.dumps(perms_limpas), usuario_id),
        )
        if not ativo:
            c.execute("DELETE FROM sessoes WHERE usuario_id = ?", (usuario_id,))
        atualizado = c.execute("SELECT * FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
    return _serializar_usuario(atualizado)


def redefinir_senha_usuario(usuario_id: int, nova_senha: str) -> None:
    if len(nova_senha) < 4:
        raise ValueError("A nova senha deve ter pelo menos 4 caracteres.")
    with _conn() as c:
        cur = c.execute("UPDATE usuarios SET senha_hash = ? WHERE id = ?", (hash_senha(nova_senha), usuario_id))
        if cur.rowcount == 0:
            raise KeyError("Usuário não encontrado.")
        c.execute("DELETE FROM sessoes WHERE usuario_id = ?", (usuario_id,))


# ==================== PACIENTES (ISOLAMENTO ESTRITO POR MÉDICO) ====================

def _gerar_codigo_prontuario(c: sqlite3.Connection) -> str:
    ano = datetime.now().year
    ultimo = c.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM pacientes").fetchone()[0]
    while True:
        cod = f"PEP-{ano}-{ultimo:04d}"
        if not c.execute("SELECT 1 FROM pacientes WHERE codigo_prontuario = ?", (cod,)).fetchone():
            return cod
        ultimo += 1


def listar_pacientes_do_medico(medico_id: int, busca: str = "") -> list[dict]:
    termo = f"%{busca.strip()}%"
    with _conn() as c:
        rows = c.execute(
            """SELECT p.*,
                      (SELECT COUNT(*) FROM consultas cs WHERE cs.paciente_id = p.id AND cs.medico_id = ?) AS total_consultas,
                      (SELECT MAX(cs.criado_em) FROM consultas cs WHERE cs.paciente_id = p.id AND cs.medico_id = ?) AS ultima_consulta
               FROM pacientes p
               WHERE p.medico_id = ?
                 AND (? = '%%' OR p.nome LIKE ? OR p.cpf LIKE ? OR p.codigo_prontuario LIKE ?)
               ORDER BY p.nome COLLATE NOCASE""",
            (medico_id, medico_id, medico_id, termo, termo, termo, termo),
        ).fetchall()
    return [dict(r) for r in rows]


def _verificar_posse_paciente(c: sqlite3.Connection, paciente_id: int, medico_id: int) -> sqlite3.Row:
    row = c.execute("SELECT * FROM pacientes WHERE id = ?", (paciente_id,)).fetchone()
    if row is None:
        raise KeyError("Paciente não encontrado.")
    if row["medico_id"] != medico_id:
        raise AcessoNegadoError("Acesso bloqueado: este paciente pertence à carteira exclusiva de outro médico (Sigilo Médico / LGPD).")
    return row


def obter_paciente_do_medico(paciente_id: int, medico_id: int) -> dict:
    with _conn() as c:
        row = _verificar_posse_paciente(c, paciente_id, medico_id)
        consultas_rows = c.execute(
            """SELECT id, criado_em, tipo_atendimento, transcricao, prontuario
               FROM consultas
               WHERE paciente_id = ? AND medico_id = ?
               ORDER BY id DESC""",
            (paciente_id, medico_id),
        ).fetchall()
    p = dict(row)
    consultas = []
    for cr in consultas_rows:
        cd = dict(cr)
        cd["prontuario"] = json.loads(cd["prontuario"])
        consultas.append(cd)
    p["consultas"] = consultas
    return p


def criar_paciente(medico_id: int, dados: dict) -> dict:
    nome = (dados.get("nome") or "").strip()
    if len(nome) < 3:
        raise ValueError("Informe o nome completo do paciente.")
    with _conn() as c:
        cod = _gerar_codigo_prontuario(c)
        cur = c.execute(
            """INSERT INTO pacientes
               (medico_id, codigo_prontuario, nome, data_nascimento, sexo, cpf, telefone,
                convenio, alergias, antecedentes, medicamentos_continuos, criado_em)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                medico_id,
                cod,
                nome,
                (dados.get("data_nascimento") or "").strip(),
                (dados.get("sexo") or "").strip(),
                (dados.get("cpf") or "").strip(),
                (dados.get("telefone") or "").strip(),
                (dados.get("convenio") or "Particular").strip(),
                (dados.get("alergias") or "").strip(),
                (dados.get("antecedentes") or "").strip(),
                (dados.get("medicamentos_continuos") or "").strip(),
                _agora(),
            ),
        )
        row = c.execute("SELECT * FROM pacientes WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def atualizar_paciente(paciente_id: int, medico_id: int, dados: dict) -> dict:
    nome = (dados.get("nome") or "").strip()
    if len(nome) < 3:
        raise ValueError("Informe o nome completo do paciente.")
    with _conn() as c:
        _verificar_posse_paciente(c, paciente_id, medico_id)
        c.execute(
            """UPDATE pacientes
               SET nome = ?, data_nascimento = ?, sexo = ?, cpf = ?, telefone = ?,
                   convenio = ?, alergias = ?, antecedentes = ?, medicamentos_continuos = ?
               WHERE id = ? AND medico_id = ?""",
            (
                nome,
                (dados.get("data_nascimento") or "").strip(),
                (dados.get("sexo") or "").strip(),
                (dados.get("cpf") or "").strip(),
                (dados.get("telefone") or "").strip(),
                (dados.get("convenio") or "Particular").strip(),
                (dados.get("alergias") or "").strip(),
                (dados.get("antecedentes") or "").strip(),
                (dados.get("medicamentos_continuos") or "").strip(),
                paciente_id,
                medico_id,
            ),
        )
        row = c.execute("SELECT * FROM pacientes WHERE id = ?", (paciente_id,)).fetchone()
    return dict(row)


def excluir_paciente(paciente_id: int, medico_id: int) -> None:
    with _conn() as c:
        _verificar_posse_paciente(c, paciente_id, medico_id)
        c.execute("DELETE FROM pacientes WHERE id = ? AND medico_id = ?", (paciente_id, medico_id))


# ==================== CONSULTAS (ISOLAMENTO ESTRITO POR MÉDICO) ====================

def salvar_consulta(
    medico_id: int,
    paciente_id: int,
    tipo_atendimento: str,
    transcricao: str,
    prontuario: dict,
    atualizar_alergias_ficha: bool = True,
) -> int:
    with _conn() as c:
        pac = _verificar_posse_paciente(c, paciente_id, medico_id)
        cur = c.execute(
            """INSERT INTO consultas (paciente_id, medico_id, criado_em, tipo_atendimento, transcricao, prontuario)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                paciente_id,
                medico_id,
                _agora(),
                (tipo_atendimento or "Consulta Ambulatorial").strip(),
                transcricao,
                json.dumps(prontuario, ensure_ascii=False),
            ),
        )
        # Se a consulta detectou novas alergias, enriquece o banner de alergias da ficha do paciente
        if atualizar_alergias_ficha:
            novas = prontuario.get("soap", {}).get("subjetivo", {}).get("alergias") or []
            atuais = [a.strip() for a in (pac["alergias"] or "").split(",") if a.strip() and "nenhuma" not in a.lower()]
            atuais_lower = {a.lower() for a in atuais}
            for item in novas:
                limpo = str(item).strip()
                if limpo and "não informado" not in limpo.lower() and "nega" not in limpo.lower() and limpo.lower() not in atuais_lower:
                    atuais.append(limpo)
                    atuais_lower.add(limpo.lower())
            if atuais:
                c.execute("UPDATE pacientes SET alergias = ? WHERE id = ?", (", ".join(atuais), paciente_id))
        return cur.lastrowid


def listar_consultas_do_medico(medico_id: int, paciente_id: int | None = None) -> list[dict]:
    with _conn() as c:
        if paciente_id is not None:
            _verificar_posse_paciente(c, paciente_id, medico_id)
            rows = c.execute(
                """SELECT cs.id, cs.criado_em, cs.tipo_atendimento, cs.paciente_id,
                          p.nome AS paciente_nome, p.codigo_prontuario
                   FROM consultas cs
                   JOIN pacientes p ON p.id = cs.paciente_id
                   WHERE cs.medico_id = ? AND cs.paciente_id = ?
                   ORDER BY cs.id DESC LIMIT 100""",
                (medico_id, paciente_id),
            ).fetchall()
        else:
            rows = c.execute(
                """SELECT cs.id, cs.criado_em, cs.tipo_atendimento, cs.paciente_id,
                          p.nome AS paciente_nome, p.codigo_prontuario
                   FROM consultas cs
                   JOIN pacientes p ON p.id = cs.paciente_id
                   WHERE cs.medico_id = ?
                   ORDER BY cs.id DESC LIMIT 100""",
                (medico_id,),
            ).fetchall()
    return [dict(r) for r in rows]


def obter_consulta_do_medico(consulta_id: int, medico_id: int) -> dict:
    with _conn() as c:
        row = c.execute(
            """SELECT cs.*, p.nome AS paciente_nome, p.codigo_prontuario,
                      p.data_nascimento, p.sexo, p.cpf, p.convenio, p.alergias AS paciente_alergias
               FROM consultas cs
               JOIN pacientes p ON p.id = cs.paciente_id
               WHERE cs.id = ?""",
            (consulta_id,),
        ).fetchone()
        if row is None:
            raise KeyError("Prontuário não encontrado.")
        if row["medico_id"] != medico_id:
            raise AcessoNegadoError("Acesso bloqueado: este prontuário pertence a outro médico (Sigilo Médico / LGPD).")
    d = dict(row)
    d["prontuario"] = json.loads(d["prontuario"])
    return d


def excluir_consulta(consulta_id: int, medico_id: int) -> None:
    with _conn() as c:
        row = c.execute("SELECT medico_id FROM consultas WHERE id = ?", (consulta_id,)).fetchone()
        if row is None:
            raise KeyError("Prontuário não encontrado.")
        if row["medico_id"] != medico_id:
            raise AcessoNegadoError("Acesso bloqueado: este prontuário pertence a outro médico.")
        c.execute("DELETE FROM consultas WHERE id = ? AND medico_id = ?", (consulta_id, medico_id))


def resumo_medico(medico_id: int) -> dict:
    hoje = datetime.now().date().isoformat()
    with _conn() as c:
        tot_pac = c.execute("SELECT COUNT(*) FROM pacientes WHERE medico_id = ?", (medico_id,)).fetchone()[0]
        tot_cons = c.execute("SELECT COUNT(*) FROM consultas WHERE medico_id = ?", (medico_id,)).fetchone()[0]
        hoje_cons = c.execute(
            "SELECT COUNT(*) FROM consultas WHERE medico_id = ? AND criado_em LIKE ?",
            (medico_id, f"{hoje}%"),
        ).fetchone()[0]
        com_alergia = c.execute(
            """SELECT COUNT(*) FROM pacientes
               WHERE medico_id = ? AND alergias != '' AND LOWER(alergias) NOT LIKE '%nenhuma%'""",
            (medico_id,),
        ).fetchone()[0]
    return {
        "total_pacientes": tot_pac,
        "total_consultas": tot_cons,
        "consultas_hoje": hoje_cons,
        "pacientes_com_alergia": com_alergia,
    }
