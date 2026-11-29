# FOCODOC — Automação Inteligente de Prontuários Eletrônicos

Plataforma web de automação de prontuários eletrônicos desenvolvida no curso de **Engenharia da Computação — Universidade de Sorocaba (UNISO)**.

O **FOCODOC** atua na escuta ativa de consultas médicas utilizando **Inteligência Artificial executada 100% localmente em GPU**, garantindo custo zero por consulta e privacidade integral dos dados clínicos em conformidade com a **LGPD** e o sigilo médico (**CFM**).

---

## Principais Funcionalidades

- **Escuta Ativa Local (`Faster-Whisper`):** captação de áudio pelo navegador (`MediaRecorder` + medidor acústico `Web Audio API`) e transcrição automática em português acelerada via **CUDA** (`Whisper large-v3-turbo`), com remoção automática do áudio temporário logo após a transcrição.
- **Organização Automática no Padrão SOAP (`Ollama` + `Qwen 2.5 7B`):** distribuição exclusiva do que foi falado na consulta dentro dos quatro eixos do prontuário médico (**Subjetivo, Objetivo, Avaliação e Plano**) utilizando restrição formal por **JSON Schema**, sem interferir na autonomia ou conduta médica.
- **Gestão de Acessos (RBAC) e Carteiras Isoladas:** perfis de **Administrador** e **Médico** com cinco permissões granulares, senhas protegidas por `PBKDF2-HMAC-SHA256`, trilha de auditoria LGPD e isolamento estrito de pacientes por profissional (`medico_id`).
- **Impressão Clínica A4:** geração de folha de prontuário formatada para impressão/PDF com identificação do paciente e assinatura/CRM do médico responsável.

---

## Tecnologias Utilizadas

| Camada | Tecnologias |
| :--- | :--- |
| **Frontend** | HTML5, CSS3 (Grid, Flexbox, `@media print`), JavaScript (ES2022), SVG, MediaRecorder API, Web Audio API |
| **Backend** | Python 3.12, `uv`, FastAPI, Uvicorn, Pydantic v2, HTTPX |
| **IA Local (GPU)** | Faster-Whisper (`large-v3-turbo`, CUDA `int8_float16`, VAD), Ollama (`qwen2.5:7b`, JSON Schema) |
| **Banco e Segurança** | SQLite 3, `hashlib` (`PBKDF2-HMAC-SHA256`), `secrets` (sessões Bearer) |
| **Infraestrutura** | Cloudflare Tunnel (`cloudflared`), PowerShell (`SetThreadExecutionState`) |

---

## Como Executar Localmente

### Pré-requisitos
- Windows 10/11 (GPU NVIDIA recomendada; possui *fallback* automático para CPU)
- [Ollama](https://ollama.com) e [uv](https://docs.astral.sh/uv/)

### Instalação e Inicialização
```powershell
# 1. Cria o ambiente virtual Python 3.12, instala dependências e baixa o modelo local
.\instalar.ps1

# 2. Inicia o servidor local em http://localhost:8000 (ou dê 2 cliques em "Iniciar FocoDoc.bat")
.\iniciar.ps1 -ApenasLocal
```

---

## Estrutura do Repositório

```text
├── backend/
│   ├── app/
│   │   ├── config.py      # Configurações de ambiente e modelos locais
│   │   ├── db.py          # Camada SQLite, RBAC, auditoria e isolamento por médico
│   │   ├── llm.py         # Integração com Ollama e saída estruturada JSON Schema
│   │   ├── main.py        # Rotas da API FastAPI e middlewares de permissão
│   │   ├── prompts.py     # Prompt documental e esquema formal do prontuário SOAP
│   │   ├── security.py    # Criptografia de senhas (PBKDF2) e tokens de sessão
│   │   └── stt.py         # Reconhecimento de voz local com Faster-Whisper (CUDA/CPU)
│   ├── static/            # Interface web (index.html, style.css, app.js)
│   ├── .env.example       # Exemplo de variáveis de ambiente
│   └── requirements.txt   # Dependências Python e bibliotecas CUDA
├── instalar.ps1           # Script de instalação automatizada
├── iniciar.ps1            # Script de inicialização e túnel HTTPS
└── Iniciar FocoDoc.bat    # Atalho rápido de execução no Windows
```

---

## Autores
- **Paulo Roberto da Rosa Junior**
- **Thiago Lucas Nunes Gonçalves**
