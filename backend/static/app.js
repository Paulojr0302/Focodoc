// FOCODOC — Plataforma de Automação Inteligente de Prontuários Eletrônicos
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

let estado = {
  token: localStorage.getItem("pep_token") || "",
  usuario: null,
  instituicao: {
    nome_instituicao: "FOCODOC",
    subtitulo_instituicao: "Automação Inteligente de Prontuários Eletrônicos",
    cnes: "Plataforma Clínica IA",
  },
  pacientes: [],
  pacienteFicha: null,
  prontuarioAtual: null,
  consultaModalAtual: null,
  usuariosAdmin: [],
};

const ROTULOS_SOAP = {
  subjetivo: ["S — Subjetivo", {
    queixa_principal: "Queixa principal",
    historia_doenca_atual: "História da doença atual (HDA)",
    antecedentes: "Antecedentes pessoais e familiares",
    medicamentos_em_uso: "Medicamentos em uso",
    alergias: "Alergias relatadas",
  }],
  objetivo: ["O — Objetivo", {
    sinais_vitais: "Sinais vitais",
    exame_fisico: "Exame físico",
    exames_complementares: "Exames complementares prévios",
  }],
  avaliacao: ["A — Avaliação", {
    hipoteses_diagnosticas: "Hipóteses diagnósticas",
    raciocinio_clinico: "Síntese e raciocínio clínico",
  }],
  plano: ["P — Plano Terapêutico", {
    prescricoes: "Prescrições",
    exames_solicitados: "Exames solicitados",
    orientacoes: "Orientações ao paciente",
    encaminhamentos: "Encaminhamentos",
    retorno: "Retorno",
  }],
};

const NOMES_PERMISSOES = {
  usar_ia_voz: "Escuta Ativa",
  usar_ia_soap: "SOAP IA",
  gerenciar_pacientes: "Pacientes",
  exportar_prontuario: "Impressão",
  excluir_registros: "Exclusão",
};

const EVENTOS_AUDITORIA = {
  LOGIN_SUCESSO: "Acesso autenticado",
  LOGIN_FALHA: "Tentativa de login inválida",
  LOGIN_BLOQUEADO: "Login bloqueado (conta inativa)",
  LOGOUT: "Sessão encerrada",
  SENHA_ALTERADA: "Senha alterada pelo usuário",
  PACIENTE_CRIADO: "Paciente cadastrado",
  PACIENTE_ATUALIZADO: "Cadastro de paciente atualizado",
  PACIENTE_EXCLUIDO: "Cadastro de paciente removido",
  IA_TRANSCRICAO: "Transcrição clínica por voz",
  IA_SOAP_GERADO: "Estruturação SOAP gerada",
  PRONTUARIO_SALVO: "Prontuário assinado",
  PRONTUARIO_EXCLUIDO: "Prontuário removido",
  ACESSO_NEGADO_LGPD: "Bloqueio de sigilo (LGPD)",
  ADMIN_USUARIO_CRIADO: "Novo usuário cadastrado",
  ADMIN_USUARIO_ATUALIZADO: "Permissões / cadastro alterados",
  ADMIN_SENHA_REDEFINIDA: "Senha redefinida pela administração",
  ADMIN_CONFIG_ALTERADA: "Configurações do sistema atualizadas",
};

// ==================== NOTIFICAÇÕES & CONFIRMAÇÃO ====================

function notificar(mensagem, tipo = "sucesso") {
  const box = $("toastContainer");
  const item = document.createElement("div");
  item.className = `toast ${tipo === "erro" ? "erro" : tipo === "aviso" ? "aviso" : ""}`;
  item.textContent = mensagem;
  box.appendChild(item);
  setTimeout(() => {
    item.style.opacity = "0";
    item.style.transition = "opacity .25s";
    setTimeout(() => item.remove(), 260);
  }, 3600);
}

function confirmarAcao(titulo, texto) {
  return new Promise((resolve) => {
    $("confirmTitulo").textContent = titulo;
    $("confirmTexto").textContent = texto;
    $("modalConfirmar").classList.remove("hidden");
    const fechar = (val) => {
      $("modalConfirmar").classList.add("hidden");
      resolve(val);
    };
    $("btnConfirmCancel").onclick = () => fechar(false);
    $("btnConfirmOk").onclick = () => fechar(true);
  });
}

// ==================== UTILITÁRIOS & API ====================

function temPermissao(chave) {
  if (!estado.usuario) return false;
  if (estado.usuario.perfil === "admin") return true;
  return Boolean(estado.usuario.permissoes?.[chave]);
}

function loading(on, msg = "Processando…") {
  $("loading").classList.toggle("hidden", !on);
  $("loadingMsg").textContent = msg;
}

async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (estado.token) headers["Authorization"] = `Bearer ${estado.token}`;
  const r = await fetch(path, { ...options, headers });
  const body = await r.json().catch(() => ({}));
  if (r.status === 401 && path !== "/api/auth/login") {
    sairLocal();
    throw new Error(body.detail || "Sua sessão expirou. Realize o login novamente.");
  }
  if (!r.ok) throw new Error(body.detail || `Erro na solicitação (${r.status})`);
  return body;
}

function calcularIdade(isoDate) {
  if (!isoDate) return "";
  const nasc = new Date(isoDate + "T00:00:00");
  if (Number.isNaN(nasc.getTime())) return "";
  const hoje = new Date();
  let idade = hoje.getFullYear() - nasc.getFullYear();
  const m = hoje.getMonth() - nasc.getMonth();
  if (m < 0 || (m === 0 && hoje.getDate() < nasc.getDate())) idade--;
  return `${idade} anos`;
}

function formatarDataHora(iso) {
  if (!iso) return "—";
  const s = iso.replace("T", " ").slice(0, 16);
  const [data, hora] = s.split(" ");
  if (!data || !data.includes("-")) return s;
  const [a, m, d] = data.split("-");
  return `${d}/${m}/${a}${hora ? " às " + hora : ""}`;
}

function iniciais(nome) {
  return (nome || "FD")
    .replace(/^Dr(a)?\.?\s+/i, "")
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() || "")
    .join("");
}

function badgeAlergia(texto) {
  const t = (texto || "").trim();
  if (!t || /nenhuma|nega/i.test(t)) return `<span class="badge ok">Nenhuma relatada</span>`;
  return `<span class="badge allergy">Alergia: ${esc(t)}</span>`;
}

// ==================== LOGIN & SESSÃO ====================

$("btnTogglePwd").onclick = () => {
  const inp = $("loginPass");
  const mostrar = inp.type === "password";
  inp.type = mostrar ? "text" : "password";
  $("btnTogglePwd").textContent = mostrar ? "Ocultar" : "Mostrar";
};

async function carregarInfoPublica() {
  try {
    const info = await fetch("/api/public/info").then((r) => r.json());
    aplicarIdentidade(info);
    const online = Boolean(info.ollama?.online);
    $("loginStatusDot").classList.toggle("offline", !online);
    $("topStatusDot").classList.toggle("offline", !online);

    const aceleracao = info.whisper?.device === "cuda" ? "GPU Local Ativa" : "Processamento Local";
    $("loginAiStatus").textContent = online
      ? `Motor de IA Local Online · ${aceleracao}`
      : "Serviço local de IA aguardando inicialização";
    $("topAiStatus").textContent = online ? aceleracao : "IA Local Indisponível";
    $("topAiPill").title = online ? `Transcrição: Whisper (${info.whisper?.device}) · Modelo: ${info.ollama?.modelo}` : "";
  } catch {
    $("loginStatusDot").classList.add("offline");
    $("topStatusDot").classList.add("offline");
    $("loginAiStatus").textContent = "Servidor desconectado";
    $("topAiStatus").textContent = "Offline";
  }
}

function aplicarIdentidade(inst) {
  if (!inst) return;
  estado.instituicao = { ...estado.instituicao, ...inst };
  const nome = estado.instituicao.nome_instituicao || "FOCODOC";
  const tag = estado.instituicao.cnes || "Plataforma Clínica IA";
  $("loginInstNome").textContent = nome;
  $("loginInstSub").textContent = estado.instituicao.subtitulo_instituicao || "";
  $("loginCnes").textContent = tag;
  $("sbInstNome").textContent = nome;
  $("sbCnes").textContent = tag;
  document.title = `${nome} · Prontuário Eletrônico Inteligente`;
}

$("loginForm").onsubmit = async (e) => {
  e.preventDefault();
  $("loginErro").classList.add("hidden");
  $("btnEntrar").disabled = true;
  try {
    const res = await api("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username: $("loginUser").value.trim(),
        senha: $("loginPass").value,
      }),
    });
    estado.token = res.token;
    localStorage.setItem("pep_token", res.token);
    estado.usuario = res.usuario;
    aplicarIdentidade(res.instituicao);
    $("loginPass").value = "";
    $("loginPass").type = "password";
    $("btnTogglePwd").textContent = "Mostrar";
    entrarNoSistema();
  } catch (err) {
    $("loginErro").textContent = err.message;
    $("loginErro").classList.remove("hidden");
  } finally {
    $("btnEntrar").disabled = false;
  }
};

function sairLocal() {
  pararGravacaoSilencioso();
  estado.token = "";
  estado.usuario = null;
  estado.pacientes = [];
  estado.prontuarioAtual = null;
  localStorage.removeItem("pep_token");
  $("appShell").classList.add("hidden");
  $("loginScreen").classList.remove("hidden");
  carregarInfoPublica();
}

$("btnLogout").onclick = async () => {
  try { await api("/api/auth/logout", { method: "POST" }); } catch { /* ignora */ }
  sairLocal();
};

function entrarNoSistema() {
  const u = estado.usuario;
  $("loginScreen").classList.add("hidden");
  $("appShell").classList.remove("hidden");

  $("userAvatar").textContent = iniciais(u.nome);
  $("userName").textContent = u.nome;
  const sub = [u.crm, u.especialidade].filter(Boolean).join(" · ") || (u.perfil === "admin" ? "Administração" : "Corpo Clínico");
  $("userRole").textContent = sub;

  const isAdmin = u.perfil === "admin";
  $("navAdminGroup").classList.toggle("hidden", !isAdmin);

  $("btnNovoPaciente").classList.toggle("hidden", !temPermissao("gerenciar_pacientes"));
  $("btnQuickPaciente").classList.toggle("hidden", !temPermissao("gerenciar_pacientes"));
  $("btnGravar").disabled = !temPermissao("usar_ia_voz");
  $("arquivoAudio").disabled = !temPermissao("usar_ia_voz");
  $("lblUploadAudio").classList.toggle("disabled", !temPermissao("usar_ia_voz"));
  $("btnSoap").disabled = !temPermissao("usar_ia_soap");

  navegar(isAdmin ? "admin" : "resumo");
}

// ==================== NAVEGAÇÃO ====================

const TITULOS_VIEW = {
  resumo: ["Painel Clínico", "Resumo de atendimentos e pacientes sob sua responsabilidade"],
  pacientes: ["Meus Pacientes", "Carteira individual protegida por sigilo médico"],
  ficha: ["Prontuário do Paciente", "Dados clínicos permanentes e histórico de evoluções"],
  atendimento: ["Novo Atendimento", "Escuta ativa e estruturação automática de prontuário SOAP"],
  historico: ["Prontuários Assinados", "Consultas registradas e finalizadas por você"],
  admin: ["Gestão e Acessos", "Administração de credenciais, permissões, parâmetros de IA e auditoria"],
};

document.querySelectorAll(".nav-btn[data-view]").forEach((btn) => {
  btn.onclick = () => navegar(btn.dataset.view);
});

async function navegar(view) {
  document.querySelectorAll(".nav-btn[data-view]").forEach((b) => {
    b.classList.toggle("active", b.dataset.view === view || (view === "ficha" && b.dataset.view === "pacientes"));
  });
  document.querySelectorAll(".view").forEach((sec) => sec.classList.add("hidden"));
  $(`view-${view}`)?.classList.remove("hidden");

  const [titulo, sub] = TITULOS_VIEW[view] || ["FOCODOC", ""];
  $("pageTitle").textContent = titulo;
  $("pageSub").textContent = sub;

  try {
    if (view === "resumo") await carregarPainelResumo();
    if (view === "pacientes") await carregarTabelaPacientes();
    if (view === "atendimento") await prepararSalaAtendimento();
    if (view === "historico") await carregarTabelaHistorico();
    if (view === "admin") await carregarPainelAdmin();
  } catch (err) {
    notificar(err.message, "erro");
  }
}

$("btnIrPacientes").onclick = () => navegar("pacientes");
$("btnNovoAtendimentoRapido").onclick = () => navegar("atendimento");
$("btnVoltarPacientes").onclick = () => navegar("pacientes");

// ==================== 1. PAINEL CLÍNICO ====================

async function carregarPainelResumo() {
  const [res, pacs, cons] = await Promise.all([
    api("/api/resumo"),
    api("/api/pacientes"),
    api("/api/consultas"),
  ]);
  estado.pacientes = pacs;
  $("kpiPacientes").textContent = res.total_pacientes;
  $("kpiHoje").textContent = res.consultas_hoje;
  $("kpiConsultas").textContent = res.total_consultas;
  $("kpiAlergias").textContent = res.pacientes_com_alergia;

  const boxP = $("resumoPacientesLista");
  boxP.innerHTML = pacs.length ? "" : `<p class="empty">Nenhum paciente cadastrado na sua carteira.</p>`;
  pacs.slice(0, 5).forEach((p) => {
    const el = document.createElement("div");
    el.className = "item-compact";
    el.innerHTML = `
      <div>
        <strong>${esc(p.nome)}</strong> <span class="code-badge">${esc(p.codigo_prontuario)}</span>
        <div class="muted small-txt">${esc([calcularIdade(p.data_nascimento), p.convenio].filter(Boolean).join(" · "))}</div>
      </div>
      <div>${badgeAlergia(p.alergias)}</div>`;
    el.onclick = () => abrirFichaPaciente(p.id);
    boxP.appendChild(el);
  });

  const boxC = $("resumoConsultasLista");
  boxC.innerHTML = cons.length ? "" : `<p class="empty">Nenhum prontuário assinado até o momento.</p>`;
  cons.slice(0, 5).forEach((c) => {
    const el = document.createElement("div");
    el.className = "item-compact";
    el.innerHTML = `
      <div>
        <strong>${esc(c.paciente_nome)}</strong>
        <div class="muted small-txt">${esc(c.tipo_atendimento)} · ${formatarDataHora(c.criado_em)}</div>
      </div>
      <span class="code-badge">#${c.id}</span>`;
    el.onclick = () => abrirModalConsulta(c.id);
    boxC.appendChild(el);
  });
}

// ==================== 2. MEUS PACIENTES & FICHA ====================

let timerBusca = null;
$("buscaPaciente").oninput = () => {
  clearTimeout(timerBusca);
  timerBusca = setTimeout(carregarTabelaPacientes, 220);
};

async function carregarTabelaPacientes() {
  const q = $("buscaPaciente").value.trim();
  const pacs = await api(`/api/pacientes?q=${encodeURIComponent(q)}`);
  estado.pacientes = pacs;
  const tb = $("tabelaPacientes");
  if (!pacs.length) {
    tb.innerHTML = `<tr><td colspan="6" class="empty">Nenhum paciente localizado na carteira de ${esc(estado.usuario.nome)}.</td></tr>`;
    return;
  }
  tb.innerHTML = "";
  pacs.forEach((p) => {
    const tr = document.createElement("tr");
    const idadeSexo = [calcularIdade(p.data_nascimento), p.sexo].filter(Boolean).join(" · ");
    tr.innerHTML = `
      <td><span class="code-badge">${esc(p.codigo_prontuario)}</span></td>
      <td>
        <strong>${esc(p.nome)}</strong>
        <div class="muted small-txt">${esc(idadeSexo)}${p.cpf ? " · CPF " + esc(p.cpf) : ""}</div>
      </td>
      <td>${esc(p.convenio || "—")}</td>
      <td>${badgeAlergia(p.alergias)}</td>
      <td>${p.total_consultas}${p.ultima_consulta ? `<div class="muted small-txt">Último: ${formatarDataHora(p.ultima_consulta)}</div>` : ""}</td>
      <td>
        <div class="row">
          <button class="btn ghost small-btn" data-ficha="${p.id}">Abrir ficha</button>
          <button class="btn primary small-btn" data-atender="${p.id}">Atender</button>
        </div>
      </td>`;
    tr.querySelector(`[data-ficha="${p.id}"]`).onclick = () => abrirFichaPaciente(p.id);
    tr.querySelector(`[data-atender="${p.id}"]`).onclick = () => iniciarAtendimentoPara(p.id);
    tb.appendChild(tr);
  });
}

function renderBannerPaciente(p, container) {
  const meta = [
    p.codigo_prontuario ? `Prontuário ${p.codigo_prontuario}` : "",
    calcularIdade(p.data_nascimento),
    p.sexo,
    p.cpf ? `CPF ${p.cpf}` : "",
    p.telefone ? `Tel. ${p.telefone}` : "",
    p.convenio,
  ].filter(Boolean);

  container.innerHTML = `
    <div class="pb-top">
      <div>
        <span class="pb-name">${esc(p.nome)}</span>
        <div class="pb-meta">${meta.map(esc).join(" · ")}</div>
      </div>
      <div>${badgeAlergia(p.alergias)}</div>
    </div>
    <div class="pb-clinical">
      <span><strong>Antecedentes:</strong> ${esc(p.antecedentes || "Sem registros prévios")}</span>
      <span><strong>Uso contínuo:</strong> ${esc(p.medicamentos_continuos || "Nenhum registrado")}</span>
    </div>`;
}

async function abrirFichaPaciente(pacienteId) {
  const p = await api(`/api/pacientes/${pacienteId}`);
  estado.pacienteFicha = p;
  await navegar("ficha");
  $("pageSub").textContent = `${p.nome} · ${p.codigo_prontuario}`;
  $("btnEditarFicha").classList.toggle("hidden", !temPermissao("gerenciar_pacientes"));
  $("btnExcluirPaciente").classList.toggle("hidden", !temPermissao("excluir_registros"));

  renderBannerPaciente(p, $("fichaCabecalho"));

  const tl = $("fichaHistorico");
  if (!p.consultas.length) {
    tl.innerHTML = `<p class="empty">Ainda não há evoluções assinadas para este paciente.</p>`;
    return;
  }
  tl.innerHTML = "";
  p.consultas.forEach((c) => {
    const s = c.prontuario?.soap || {};
    const div = document.createElement("div");
    div.className = "tl-item";
    div.innerHTML = `
      <div class="tl-head">
        <div>
          <strong>Registro #${c.id} — ${esc(c.tipo_atendimento)}</strong>
          <span class="muted small-txt"> · ${formatarDataHora(c.criado_em)}</span>
        </div>
        <button class="btn ghost small-btn" data-ver="${c.id}">Visualizar prontuário</button>
      </div>
      <div class="tl-grid">
        <div><strong>Queixa (S):</strong> ${esc(s.subjetivo?.queixa_principal || "—")}</div>
        <div><strong>Objetivo (O):</strong> ${esc(s.objetivo?.sinais_vitais || "—")}</div>
        <div><strong>Avaliação (A):</strong> ${esc((s.avaliacao?.hipoteses_diagnosticas || []).join("; ") || "—")}</div>
        <div><strong>Conduta (P):</strong> ${esc((s.plano?.prescricoes || []).join("; ") || s.plano?.orientacoes || "—")}</div>
      </div>`;
    div.querySelector(`[data-ver="${c.id}"]`).onclick = () => abrirModalConsulta(c.id);
    tl.appendChild(div);
  });
}

$("btnEditarFicha").onclick = () => {
  if (estado.pacienteFicha) abrirModalPaciente(estado.pacienteFicha);
};

$("btnExcluirPaciente").onclick = async () => {
  const p = estado.pacienteFicha;
  if (!p) return;
  const ok = await confirmarAcao(
    "Excluir ficha do paciente",
    `Esta ação removerá permanentemente o cadastro de "${p.nome}" e todas as consultas associadas.`
  );
  if (!ok) return;
  try {
    await api(`/api/pacientes/${p.id}`, { method: "DELETE" });
    notificar("Cadastro do paciente removido.");
    navegar("pacientes");
  } catch (err) {
    notificar(err.message, "erro");
  }
};

$("btnAtenderDaFicha").onclick = () => {
  if (estado.pacienteFicha) iniciarAtendimentoPara(estado.pacienteFicha.id);
};

function abrirModalPaciente(pac = null) {
  $("tituloModalPaciente").textContent = pac ? `Editar Cadastro · ${pac.codigo_prontuario}` : "Novo Paciente";
  $("pacId").value = pac?.id || "";
  $("pacNome").value = pac?.nome || "";
  $("pacNasc").value = pac?.data_nascimento || "";
  $("pacSexo").value = pac?.sexo || "";
  $("pacCpf").value = pac?.cpf || "";
  $("pacTel").value = pac?.telefone || "";
  $("pacConvenio").value = pac?.convenio || "Particular";
  $("pacAlergias").value = pac?.alergias || "";
  $("pacAntecedentes").value = pac?.antecedentes || "";
  $("pacMeds").value = pac?.medicamentos_continuos || "";
  $("modalPaciente").classList.remove("hidden");
}

$("btnNovoPaciente").onclick = () => abrirModalPaciente(null);
$("btnQuickPaciente").onclick = () => abrirModalPaciente(null);

$("formPaciente").onsubmit = async (e) => {
  e.preventDefault();
  const id = $("pacId").value;
  const payload = {
    nome: $("pacNome").value,
    data_nascimento: $("pacNasc").value,
    sexo: $("pacSexo").value,
    cpf: $("pacCpf").value,
    telefone: $("pacTel").value,
    convenio: $("pacConvenio").value,
    alergias: $("pacAlergias").value,
    antecedentes: $("pacAntecedentes").value,
    medicamentos_continuos: $("pacMeds").value,
  };
  try {
    const salvo = await api(id ? `/api/pacientes/${id}` : "/api/pacientes", {
      method: id ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    $("modalPaciente").classList.add("hidden");
    notificar(id ? "Cadastro atualizado com sucesso." : `Paciente ${salvo.nome} cadastrado.`);

    if (!$("view-atendimento").classList.contains("hidden")) {
      await prepararSalaAtendimento(salvo.id);
    } else if (id && !$("view-ficha").classList.contains("hidden")) {
      await abrirFichaPaciente(salvo.id);
    } else {
      await carregarTabelaPacientes();
    }
  } catch (err) {
    notificar(err.message, "erro");
  }
};

// ==================== 3. NOVO ATENDIMENTO ====================

async function iniciarAtendimentoPara(pacienteId) {
  await navegar("atendimento");
  await prepararSalaAtendimento(pacienteId);
}

async function prepararSalaAtendimento(selecionarId = null) {
  const pacs = await api("/api/pacientes");
  estado.pacientes = pacs;
  const sel = $("selPacienteAtend");
  const atual = selecionarId || Number(sel.value) || pacs[0]?.id || "";
  sel.innerHTML = pacs.length
    ? pacs.map((p) => `<option value="${p.id}">${esc(p.nome)} (${esc(p.codigo_prontuario)})</option>`).join("")
    : `<option value="">Cadastre um paciente para iniciar</option>`;
  if (atual) sel.value = String(atual);
  atualizarBannerAtendimento();
}

$("selPacienteAtend").onchange = atualizarBannerAtendimento;

function atualizarBannerAtendimento() {
  const id = Number($("selPacienteAtend").value);
  const p = estado.pacientes.find((x) => x.id === id);
  const banner = $("atendBannerPaciente");
  if (!p) {
    banner.classList.add("hidden");
    return;
  }
  renderBannerPaciente(p, banner);
  banner.classList.remove("hidden");
}

let recorder = null, chunks = [], timerId = null, inicio = 0;
let audioCtx = null, vuAnim = null, mediaStream = null;

function pararGravacaoSilencioso() {
  if (vuAnim) cancelAnimationFrame(vuAnim);
  if (audioCtx) { audioCtx.close().catch(() => {}); audioCtx = null; }
  if (mediaStream) { mediaStream.getTracks().forEach((t) => t.stop()); mediaStream = null; }
  clearInterval(timerId);
  $("vuBar").style.width = "0%";
  $("btnGravar").textContent = "Iniciar Escuta Ativa";
  $("btnGravar").classList.remove("recording");
}

$("btnGravar").onclick = async () => {
  if (recorder && recorder.state === "recording") {
    recorder.stop();
    return;
  }
  if (!navigator.mediaDevices?.getUserMedia) {
    notificar("A captura de microfone exige conexão segura HTTPS ou acesso local.", "erro");
    return;
  }
  try {
    mediaStream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
    });
  } catch {
    notificar("Não foi possível acessar o microfone. Verifique a permissão no navegador.", "erro");
    return;
  }

  audioCtx = new (window.AudioContext || window.webkitAudioContext)();
  const source = audioCtx.createMediaStreamSource(mediaStream);
  const analyser = audioCtx.createAnalyser();
  analyser.fftSize = 256;
  source.connect(analyser);
  const buf = new Uint8Array(analyser.frequencyBinCount);
  const loopVu = () => {
    analyser.getByteFrequencyData(buf);
    const avg = buf.reduce((a, b) => a + b, 0) / buf.length;
    $("vuBar").style.width = `${Math.min(100, avg * 2.2)}%`;
    vuAnim = requestAnimationFrame(loopVu);
  };
  loopVu();

  recorder = new MediaRecorder(mediaStream);
  chunks = [];
  recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
  recorder.onstop = async () => {
    const tipo = recorder.mimeType;
    pararGravacaoSilencioso();
    const blob = new Blob(chunks, { type: tipo });
    await enviarAudioWhisper(blob, "consulta.webm");
  };

  recorder.start(1000);
  inicio = Date.now();
  timerId = setInterval(() => {
    const s = Math.floor((Date.now() - inicio) / 1000);
    $("timer").textContent = `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
  }, 500);
  $("btnGravar").textContent = "Encerrar e Transcrever";
  $("btnGravar").classList.add("recording");
  $("recInfo").textContent = "Escuta em andamento — conduza a consulta naturalmente.";
};

$("arquivoAudio").onchange = (e) => {
  const f = e.target.files[0];
  if (f) {
    enviarAudioWhisper(f, f.name);
    e.target.value = "";
  }
};

async function enviarAudioWhisper(blob, nome) {
  const fd = new FormData();
  fd.append("audio", blob, nome);
  loading(true, "Transcrevendo diálogo clínico…");
  try {
    const r = await api("/api/transcrever", { method: "POST", body: fd });
    $("transcricao").value = r.texto;
    $("recInfo").textContent = `Transcrição concluída (${r.duracao_audio_s}s de áudio em ${r.tempo_processamento_s}s).`;
    if (r.texto.length > 20 && temPermissao("usar_ia_soap")) {
      await gerarSoap();
    }
  } catch (err) {
    notificar(err.message, "erro");
  } finally {
    loading(false);
  }
}

$("btnSoap").onclick = gerarSoap;

async function gerarSoap() {
  const transcricao = $("transcricao").value.trim();
  if (!transcricao) return notificar("Realize a escuta ou preencha a transcrição antes de estruturar o SOAP.", "aviso");
  const pacienteId = Number($("selPacienteAtend").value) || null;

  loading(true, "Organizando transcrição nos campos do prontuário SOAP…");
  try {
    const r = await api("/api/soap", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ transcricao, paciente_id: pacienteId }),
    });
    renderizarSoap(r);
    const m = r.metricas || {};
    $("metricas").textContent = `Organizado em ${m.tempo_processamento_s}s`;
    notificar("Prontuário SOAP organizado. Revise os campos antes de assinar.");
  } catch (err) {
    notificar(err.message, "erro");
  } finally {
    loading(false);
  }
}

const paraTexto = (v) => (Array.isArray(v) ? v.join("\n") : v ?? "");

function renderizarSoap(r) {
  estado.prontuarioAtual = r;

  const soap = $("soapContainer");
  soap.className = "soap";
  soap.innerHTML = "";
  for (const [sec, [titulo, campos]] of Object.entries(ROTULOS_SOAP)) {
    const div = document.createElement("div");
    div.className = "soap-sec";
    div.innerHTML = `<h4>${titulo}</h4>`;
    for (const [campo, rotulo] of Object.entries(campos)) {
      const valorOriginal = r.soap?.[sec]?.[campo];
      const c = document.createElement("div");
      c.className = "campo";
      c.innerHTML = `<label>${rotulo}</label>`;
      const ta = document.createElement("textarea");
      ta.value = paraTexto(valorOriginal);
      ta.rows = Math.max(1, ta.value.split("\n").length);
      ta.oninput = () => {
        r.soap[sec][campo] = Array.isArray(valorOriginal)
          ? ta.value.split("\n").map((s) => s.trim()).filter(Boolean)
          : ta.value;
      };
      c.appendChild(ta);
      div.appendChild(c);
    }
    soap.appendChild(div);
  }

  $("btnSalvarConsulta").disabled = false;
  $("btnCopiar").disabled = false;
  $("btnImprimirAtual").disabled = !temPermissao("exportar_prontuario");
}

function soapComoTextoPlano(prontuario) {
  return Object.entries(ROTULOS_SOAP).map(([sec, [titulo, campos]]) =>
    `${titulo}\n` + Object.entries(campos).map(([c, rot]) => `${rot}: ${paraTexto(prontuario.soap?.[sec]?.[c]).replace(/\n/g, "; ")}`).join("\n")
  ).join("\n\n");
}

$("btnCopiar").onclick = async () => {
  if (!estado.prontuarioAtual) return;
  await navigator.clipboard.writeText(soapComoTextoPlano(estado.prontuarioAtual));
  notificar("Prontuário copiado para a área de transferência.");
};

$("btnSalvarConsulta").onclick = async () => {
  const pacienteId = Number($("selPacienteAtend").value);
  if (!pacienteId) return notificar("Selecione ou cadastre um paciente antes de assinar.", "aviso");
  if (!estado.prontuarioAtual) return;

  try {
    const { id } = await api("/api/consultas", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        paciente_id: pacienteId,
        tipo_atendimento: $("selTipoAtend").value,
        transcricao: $("transcricao").value,
        prontuario: estado.prontuarioAtual,
      }),
    });
    notificar(`Prontuário #${id} assinado e arquivado na ficha do paciente.`);
    $("transcricao").value = "";
    $("timer").textContent = "00:00";
    $("metricas").textContent = "";
    estado.prontuarioAtual = null;
    $("soapContainer").className = "soap empty";
    $("soapContainer").textContent = "Aguardando transcrição para estruturação automática nos eixos Subjetivo, Objetivo, Avaliação e Plano.";
    $("btnSalvarConsulta").disabled = true;
    await abrirFichaPaciente(pacienteId);
  } catch (err) {
    notificar(err.message, "erro");
  }
};

$("btnImprimirAtual").onclick = () => {
  const id = Number($("selPacienteAtend").value);
  const p = estado.pacientes.find((x) => x.id === id) || { nome: "Não selecionado", codigo_prontuario: "—" };
  imprimirProntuario({
    paciente_nome: p.nome,
    codigo_prontuario: p.codigo_prontuario,
    cpf: p.cpf,
    convenio: p.convenio,
    paciente_alergias: p.alergias,
    tipo_atendimento: $("selTipoAtend").value,
    criado_em: new Date().toISOString().slice(0, 16),
    prontuario: estado.prontuarioAtual,
  });
};

// ==================== 4. PRONTUÁRIOS ASSINADOS & IMPRESSÃO ====================

async function carregarTabelaHistorico() {
  const lista = await api("/api/consultas");
  const tb = $("tabelaHistorico");
  if (!lista.length) {
    tb.innerHTML = `<tr><td colspan="6" class="empty">Nenhum prontuário assinado por ${esc(estado.usuario.nome)}.</td></tr>`;
    return;
  }
  tb.innerHTML = "";
  lista.forEach((c) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong>#${c.id}</strong></td>
      <td>${formatarDataHora(c.criado_em)}</td>
      <td><span class="code-badge">${esc(c.codigo_prontuario)}</span></td>
      <td><strong>${esc(c.paciente_nome)}</strong></td>
      <td>${esc(c.tipo_atendimento)}</td>
      <td><button class="btn ghost small-btn">Visualizar</button></td>`;
    tr.querySelector("button").onclick = () => abrirModalConsulta(c.id);
    tb.appendChild(tr);
  });
}

async function abrirModalConsulta(consultaId) {
  const c = await api(`/api/consultas/${consultaId}`);
  estado.consultaModalAtual = c;
  $("verConsTitulo").textContent = `Registro #${c.id} · ${c.paciente_nome} (${c.codigo_prontuario})`;
  $("btnImprimirModal").classList.toggle("hidden", !temPermissao("exportar_prontuario"));
  $("btnExcluirConsultaModal").classList.toggle("hidden", !temPermissao("excluir_registros"));

  let html = `<p class="muted small-txt">${esc(c.tipo_atendimento)} · ${formatarDataHora(c.criado_em)} · Convênio: ${esc(c.convenio || "—")}</p>`;
  for (const [sec, [titulo, campos]] of Object.entries(ROTULOS_SOAP)) {
    html += `<div class="soap-sec"><h4>${titulo}</h4>`;
    for (const [campo, rotulo] of Object.entries(campos)) {
      const val = paraTexto(c.prontuario?.soap?.[sec]?.[campo]).replace(/\n/g, "; ") || "Não informado";
      html += `<p style="margin:.28rem 0"><strong>${rotulo}:</strong> ${esc(val)}</p>`;
    }
    html += `</div>`;
  }
  $("verConsConteudo").innerHTML = html;
  $("modalConsulta").classList.remove("hidden");
}

$("btnImprimirModal").onclick = () => {
  if (estado.consultaModalAtual) imprimirProntuario(estado.consultaModalAtual);
};

$("btnExcluirConsultaModal").onclick = async () => {
  const c = estado.consultaModalAtual;
  if (!c) return;
  const ok = await confirmarAcao(
    "Excluir prontuário",
    `Confirma remover permanentemente o Registro #${c.id} de ${c.paciente_nome}?`
  );
  if (!ok) return;
  try {
    await api(`/api/consultas/${c.id}`, { method: "DELETE" });
    $("modalConsulta").classList.add("hidden");
    notificar("Prontuário excluído.");
    if (!$("view-ficha").classList.contains("hidden") && estado.pacienteFicha) {
      await abrirFichaPaciente(estado.pacienteFicha.id);
    } else {
      await carregarTabelaHistorico();
    }
  } catch (err) {
    notificar(err.message, "erro");
  }
};

function imprimirProntuario(dados) {
  if (!temPermissao("exportar_prontuario")) return notificar("Permissão de impressão não habilitada para seu usuário.", "erro");
  const u = estado.usuario;
  let secsHtml = "";
  for (const [sec, [titulo, campos]] of Object.entries(ROTULOS_SOAP)) {
    secsHtml += `<div class="print-sec"><h3>${titulo}</h3>`;
    for (const [campo, rotulo] of Object.entries(campos)) {
      const val = paraTexto(dados.prontuario?.soap?.[sec]?.[campo]).replace(/\n/g, "; ") || "Não informado";
      secsHtml += `<div><strong>${rotulo}:</strong> ${esc(val)}</div>`;
    }
    secsHtml += `</div>`;
  }

  $("printArea").innerHTML = `
    <div class="print-header">
      <div>
        <strong style="font-size:14pt">${esc(estado.instituicao.nome_instituicao)}</strong><br/>
        <span>${esc(estado.instituicao.subtitulo_instituicao || "Registro Eletrônico de Atendimento Clínico")}</span>
      </div>
      <div style="text-align:right">
        <strong>Data:</strong> ${formatarDataHora(dados.criado_em)}<br/>
        <strong>Modalidade:</strong> ${esc(dados.tipo_atendimento)}
      </div>
    </div>
    <div class="print-pac">
      <strong>Paciente:</strong> ${esc(dados.paciente_nome)} &nbsp;|&nbsp;
      <strong>Prontuário:</strong> ${esc(dados.codigo_prontuario)} &nbsp;|&nbsp;
      <strong>CPF:</strong> ${esc(dados.cpf || "—")} &nbsp;|&nbsp;
      <strong>Alergias:</strong> ${esc(dados.paciente_alergias || "Nenhuma relatada")}
    </div>
    ${secsHtml}
    <div class="print-sign">
      <div class="line">
        <strong>${esc(u.nome)}</strong><br/>
        ${esc([u.crm, u.especialidade].filter(Boolean).join(" — "))}
      </div>
    </div>`;
  window.print();
}

// ==================== 5. ADMINISTRAÇÃO DO SISTEMA ====================

document.querySelectorAll(".tab-btn[data-tab]").forEach((btn) => {
  btn.onclick = () => {
    document.querySelectorAll(".tab-btn[data-tab]").forEach((b) => b.classList.toggle("active", b === btn));
    document.querySelectorAll(".admin-tab").forEach((t) => t.classList.add("hidden"));
    $(`adminTab-${btn.dataset.tab}`).classList.remove("hidden");
    if (btn.dataset.tab === "usuarios") carregarUsuariosAdmin();
    if (btn.dataset.tab === "config") carregarConfigAdmin();
    if (btn.dataset.tab === "auditoria") carregarAuditoriaAdmin();
  };
});

async function carregarPainelAdmin() {
  await carregarUsuariosAdmin();
}

async function carregarUsuariosAdmin() {
  const lista = await api("/api/admin/usuarios");
  estado.usuariosAdmin = lista;
  const tb = $("tabelaUsuarios");
  tb.innerHTML = "";
  lista.forEach((u) => {
    const permsHtml = Object.entries(NOMES_PERMISSOES)
      .filter(([k]) => u.perfil === "admin" || u.permissoes?.[k])
      .map(([, label]) => `<span class="perm-pill">${label}</span>`)
      .join("");

    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong>${esc(u.nome)}</strong></td>
      <td><span class="code-badge">${esc(u.username)}</span></td>
      <td><span class="badge ${u.perfil === "admin" ? "role-admin" : "role-medico"}">${u.perfil === "admin" ? "Administrador" : "Médico(a)"}</span></td>
      <td>${esc([u.crm, u.especialidade].filter(Boolean).join(" · ") || "—")}</td>
      <td>${u.total_pacientes} pac. · ${u.total_consultas} atend.</td>
      <td>${permsHtml || "<span class='muted small-txt'>Nenhuma</span>"}</td>
      <td><span class="badge ${u.ativo ? "ok" : "inactive"}">${u.ativo ? "Ativo" : "Inativo"}</span></td>
      <td>
        <div class="row">
          <button class="btn ghost small-btn" data-edit="${u.id}">Permissões</button>
          <button class="btn ghost small-btn" data-pwd="${u.id}">Redefinir senha</button>
        </div>
      </td>`;
    tr.querySelector(`[data-edit="${u.id}"]`).onclick = () => abrirModalUsuario(u);
    tr.querySelector(`[data-pwd="${u.id}"]`).onclick = () => abrirModalResetSenha(u);
    tb.appendChild(tr);
  });
}

function abrirModalUsuario(u = null) {
  $("tituloModalUsuario").textContent = u ? `Permissões e Cadastro · ${u.nome}` : "Cadastrar Novo Usuário";
  $("usrId").value = u?.id || "";
  $("usrNome").value = u?.nome || "";
  $("usrLogin").value = u?.username || "";
  $("usrLogin").disabled = Boolean(u);
  $("usrSenhaWrap").classList.toggle("hidden", Boolean(u));
  $("usrSenha").required = !u;
  $("usrSenha").value = "";
  $("usrPerfil").value = u?.perfil || "medico";
  $("usrCrm").value = u?.crm || "";
  $("usrEsp").value = u?.especialidade || "";

  const perms = u?.permissoes || { usar_ia_voz: true, usar_ia_soap: true, gerenciar_pacientes: true, exportar_prontuario: true, excluir_registros: false };
  $("permVoz").checked = Boolean(perms.usar_ia_voz);
  $("permSoap").checked = Boolean(perms.usar_ia_soap);
  $("permPacientes").checked = Boolean(perms.gerenciar_pacientes);
  $("permExportar").checked = Boolean(perms.exportar_prontuario);
  $("permExcluir").checked = Boolean(perms.excluir_registros);

  $("usrAtivoWrap").classList.toggle("hidden", !u || u.username.toLowerCase() === "admin");
  $("usrAtivo").checked = u ? Boolean(u.ativo) : true;

  $("modalUsuario").classList.remove("hidden");
}

$("btnNovoUsuario").onclick = () => abrirModalUsuario(null);

$("formUsuario").onsubmit = async (e) => {
  e.preventDefault();
  const id = $("usrId").value;
  const permissoes = {
    usar_ia_voz: $("permVoz").checked,
    usar_ia_soap: $("permSoap").checked,
    gerenciar_pacientes: $("permPacientes").checked,
    exportar_prontuario: $("permExportar").checked,
    excluir_registros: $("permExcluir").checked,
  };
  try {
    if (id) {
      await api(`/api/admin/usuarios/${id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          nome: $("usrNome").value,
          perfil: $("usrPerfil").value,
          crm: $("usrCrm").value,
          especialidade: $("usrEsp").value,
          ativo: $("usrAtivo").checked,
          permissoes,
        }),
      });
      notificar("Permissões e cadastro atualizados.");
    } else {
      await api("/api/admin/usuarios", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: $("usrLogin").value,
          senha: $("usrSenha").value,
          nome: $("usrNome").value,
          perfil: $("usrPerfil").value,
          crm: $("usrCrm").value,
          especialidade: $("usrEsp").value,
          permissoes,
        }),
      });
      notificar("Novo usuário criado com sucesso.");
    }
    $("modalUsuario").classList.add("hidden");
    await carregarUsuariosAdmin();
  } catch (err) {
    notificar(err.message, "erro");
  }
};

function abrirModalResetSenha(u) {
  $("resetSenhaTitulo").textContent = `Redefinir Senha · ${u.nome}`;
  $("resetUsrId").value = u.id;
  $("resetNovaSenha").value = "";
  $("modalResetSenha").classList.remove("hidden");
  setTimeout(() => $("resetNovaSenha").focus(), 50);
}

$("formResetSenha").onsubmit = async (e) => {
  e.preventDefault();
  const id = $("resetUsrId").value;
  try {
    await api(`/api/admin/usuarios/${id}/senha`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ nova_senha: $("resetNovaSenha").value }),
    });
    $("modalResetSenha").classList.add("hidden");
    notificar("Senha redefinida com sucesso.");
  } catch (err) {
    notificar(err.message, "erro");
  }
};

async function carregarConfigAdmin() {
  const data = await api("/api/admin/configuracoes");
  const cfg = data.configuracoes;
  $("cfgNomeInst").value = cfg.nome_instituicao || "FOCODOC";
  $("cfgCnes").value = cfg.cnes || "Plataforma Clínica IA";
  $("cfgSubInst").value = cfg.subtitulo_instituicao || "";
  $("cfgTemp").value = cfg.ollama_temperature || "0.2";
  $("cfgSessaoHoras").value = cfg.duracao_sessao_horas || "12";

  const modelos = data.modelos_ollama?.length ? data.modelos_ollama : [cfg.ollama_model];
  if (!modelos.includes(cfg.ollama_model)) modelos.unshift(cfg.ollama_model);
  $("cfgOllamaModel").innerHTML = modelos.map((m) => `<option value="${esc(m)}">${esc(m)}</option>`).join("");
  $("cfgOllamaModel").value = cfg.ollama_model;
}

$("formConfigAdmin").onsubmit = async (e) => {
  e.preventDefault();
  try {
    const payload = {
      nome_instituicao: $("cfgNomeInst").value.trim(),
      cnes: $("cfgCnes").value.trim(),
      subtitulo_instituicao: $("cfgSubInst").value.trim(),
      ollama_model: $("cfgOllamaModel").value,
      ollama_temperature: $("cfgTemp").value,
      duracao_sessao_horas: $("cfgSessaoHoras").value,
      mostrar_dica_login: "false",
    };
    const salvas = await api("/api/admin/configuracoes", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    aplicarIdentidade(salvas);
    carregarInfoPublica();
    notificar("Configurações da plataforma salvas.");
  } catch (err) {
    notificar(err.message, "erro");
  }
};

async function carregarAuditoriaAdmin() {
  const logs = await api("/api/admin/auditoria");
  const tb = $("tabelaAuditoria");
  if (!logs.length) {
    tb.innerHTML = `<tr><td colspan="5" class="empty">Nenhum evento registrado até o momento.</td></tr>`;
    return;
  }
  tb.innerHTML = logs.map((l) => {
    const isBloq = l.acao.includes("NEGADO") || l.acao.includes("FALHA") || l.acao.includes("BLOQUEADO");
    const rotulo = EVENTOS_AUDITORIA[l.acao] || l.acao;
    return `
      <tr>
        <td>${formatarDataHora(l.criado_em)}</td>
        <td><strong>${esc(l.usuario_nome || "—")}</strong></td>
        <td><span class="badge ${isBloq ? "allergy" : "role-medico"}">${esc(rotulo)}</span></td>
        <td>${esc(l.detalhe || "—")}</td>
        <td class="muted small-txt">${esc(l.ip || "local")}</td>
      </tr>`;
  }).join("");
}

// ==================== ALTERAR PRÓPRIA SENHA & FECHAR MODAIS ====================

$("btnTrocarSenha").onclick = () => {
  $("minhaSenhaAtual").value = "";
  $("minhaSenhaNova").value = "";
  $("modalMinhaSenha").classList.remove("hidden");
};

$("formMinhaSenha").onsubmit = async (e) => {
  e.preventDefault();
  try {
    await api("/api/auth/alterar-senha", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        senha_atual: $("minhaSenhaAtual").value,
        nova_senha: $("minhaSenhaNova").value,
      }),
    });
    $("modalMinhaSenha").classList.add("hidden");
    notificar("Sua senha foi atualizada com sucesso.");
  } catch (err) {
    notificar(err.message, "erro");
  }
};

document.querySelectorAll("[data-close]").forEach((btn) => {
  btn.onclick = () => $(btn.dataset.close)?.classList.add("hidden");
});

// ==================== INICIALIZAÇÃO ====================

(async () => {
  await carregarInfoPublica();
  if (estado.token) {
    try {
      const res = await api("/api/auth/me");
      estado.usuario = res.usuario;
      aplicarIdentidade(res.instituicao);
      entrarNoSistema();
    } catch {
      sairLocal();
    }
  }
  setInterval(carregarInfoPublica, 20000);
})();
