// ============================================================
// Integração do Dashboard Saldo+
// Paleta oficial (extraída do CSS publicado em osaldopositivo.com.br):
// Navy, Teal, Laranja, Rosa, Roxo
// ============================================================

const API_BASE = 'https://dados-periodicos.onrender.com/api/v1';
const NAVY = '#002364', TEAL = '#00B4AA', ORANGE = '#EC8322', PINK = '#FC027D', PURPLE = '#605BE5';

// ---------- Sessão / autenticação ----------
// Frontend é estático (GitHub Pages) chamando a API cross-origin, então
// a "sessão" é um token JWT guardado no localStorage — mandado em
// Authorization: Bearer em toda chamada. Quem garante de verdade que só
// autenticado vê dado é a API (ver app/auth.py:get_current_user no
// backend); isso aqui só evita mostrar a tela sem token.
const AUTH_STORAGE_KEY = 'saldo_auth';

function lerAuth() {
    try {
        return JSON.parse(localStorage.getItem(AUTH_STORAGE_KEY) || 'null');
    } catch {
        return null;
    }
}

function fazerLogout() {
    localStorage.removeItem(AUTH_STORAGE_KEY);
    window.location.replace('login.html');
}

// Roda antes de qualquer outra coisa no arquivo — se não tem sessão,
// manda pro login sem nem tentar carregar o resto da página.
const AUTH_ATUAL = lerAuth();
if (!AUTH_ATUAL) {
    window.location.replace('login.html');
}

// fetch com o header de autenticação já embutido — usar em toda chamada
// à API. Em 401 (token expirado/inválido), desloga e manda pro login em
// vez de deixar a tela com dado quebrado.
async function fetchAutenticado(url, options = {}) {
    const auth = lerAuth();
    const res = await fetch(url, {
        ...options,
        headers: { ...(options.headers || {}), 'Authorization': `Bearer ${auth ? auth.token : ''}` },
    });
    if (res.status === 401) {
        fazerLogout();
        throw new Error('Sessão expirada.');
    }
    return res;
}

// Baixa um arquivo autenticado (PDF/Excel) — um <a href> comum não
// consegue mandar o header de autenticação, então busca como blob e
// aciona o download programaticamente.
async function baixarArquivoAutenticado(url, nomeArquivo) {
    let res;
    try {
        res = await fetchAutenticado(url);
    } catch (err) {
        // fetch rejeitado (sem internet, CORS bloqueado, backend fora do
        // ar) nunca chega no `!res.ok` abaixo — sem esse catch, o erro
        // ficava só no console e o usuário via o botão travado sem
        // nenhum aviso, parecendo que "não fazia nada".
        console.error('Falha ao baixar arquivo (requisição não completou):', err);
        alert('Não foi possível baixar o arquivo agora. Verifique sua conexão e tente novamente.');
        return;
    }
    if (!res.ok) {
        let detalhe = '';
        try {
            const corpo = await res.json();
            if (corpo && corpo.detail) detalhe = ` ${corpo.detail}`;
        } catch {
            // resposta de erro não veio como JSON — segue sem detalhe.
        }
        console.error(`Falha ao baixar arquivo: HTTP ${res.status}.${detalhe}`);
        alert(`Não foi possível baixar o arquivo agora.${detalhe}`);
        return;
    }
    const blob = await res.blob();
    const urlBlob = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = urlBlob;
    link.download = nomeArquivo;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(urlBlob);
}

// Exporta um gráfico (Chart.js desenha direto num <canvas>, então
// toDataURL já devolve a imagem final) como PDF, com a data/hora da
// exportação e o filtro ativo no momento — pra quem abrir o PDF depois
// saber exatamente de quando é aquele retrato do painel.
function baixarGraficoPDF(canvasId, titulo) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || canvas.hidden || !canvas.toDataURL) {
        alert('Esse gráfico ainda não tem dado carregado pra exportar.');
        return;
    }

    const { jsPDF } = window.jspdf;
    const doc = new jsPDF({ orientation: 'landscape', unit: 'pt', format: 'a4' });
    const pageWidth = doc.internal.pageSize.getWidth();
    const margin = 40;

    doc.setFont('helvetica', 'bold');
    doc.setFontSize(16);
    doc.setTextColor(0, 35, 100);
    doc.text('Saldo+', margin, 40);

    doc.setFontSize(13);
    doc.setTextColor(27, 33, 64);
    doc.text(titulo, margin, 62);

    const filtroSelect = document.getElementById('filtro-select');
    const filtroTexto = filtroSelect?.selectedOptions[0]?.textContent || '';
    const agora = new Date();
    const dataFormatada = `${agora.toLocaleDateString('pt-BR')} às ${agora.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })}`;

    doc.setFont('helvetica', 'normal');
    doc.setFontSize(10);
    doc.setTextColor(107, 113, 146);
    doc.text(`${filtroTexto} · Gerado em ${dataFormatada}`, margin, 80);

    const imgWidth = pageWidth - margin * 2;
    const imgHeight = imgWidth * (canvas.height / canvas.width);
    const itensLegenda = [...document.querySelectorAll(`#legenda-${canvasId} li`)];
    if (itensLegenda.length) {
        // Gráfico com legenda em HTML (Distribuição por Módulo): rosca à
        // esquerda, lista de módulos à direita — senão o PDF sairia só
        // com a rosca, sem dizer qual cor é qual módulo.
        const alturaImg = 360;
        const larguraImg = alturaImg * (canvas.width / canvas.height);
        doc.addImage(canvas.toDataURL('image/png', 1.0), 'PNG', margin, 100, larguraImg, alturaImg);
        const xLegenda = margin + larguraImg + 30;
        doc.setFontSize(9);
        itensLegenda.forEach((li, i) => {
            const y = 110 + i * 22;
            doc.setFillColor(li.dataset.cor);
            doc.rect(xLegenda, y - 7, 8, 8, 'F');
            doc.setTextColor(27, 33, 64);
            doc.text(li.querySelector('.legenda-modulo-nome').textContent, xLegenda + 14, y);
            doc.setTextColor(107, 113, 146);
            doc.text(li.querySelector('.legenda-modulo-valor').textContent, pageWidth - margin, y, { align: 'right' });
        });
    } else {
        doc.addImage(canvas.toDataURL('image/png', 1.0), 'PNG', margin, 100, imgWidth, imgHeight);
    }

    const slug = titulo.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
    doc.save(`${slug}-${agora.toISOString().slice(0, 10)}.pdf`);
}

Chart.defaults.font.family = "'Poppins', system-ui, sans-serif";
Chart.defaults.color = '#6B7192';

const PALETA = [TEAL, ORANGE, PINK, PURPLE, '#10B981', NAVY];

let chartTrilhas = null;
let chartAtivosEscola = null;
let chartSemanal = null;
let mapaGeografico = null;
let marcadoresMapa = [];
let ALERTAS_ATUAIS = []; // última lista carregada — a busca filtra em cima dela, sem refazer a chamada

// Funções utilitárias de formatação
const fmtInt = (num) => new Intl.NumberFormat('pt-BR').format(num || 0);
const fmtPct = (num) => (num || 0).toFixed(1) + '%';
function setKpi(id, text) { const el = document.getElementById(id); if (el) el.textContent = text; }

// Nome/login de aluno, turma e escola vêm da Ludos — cadastrados por
// gente de várias escolas, não é um dado confiável pra jogar direto em
// innerHTML. Escapa antes de montar qualquer HTML com esses campos
// (serve tanto pra texto quanto pra dentro de atributo, tipo data-turma).
function escapeHtml(valor) {
    return String(valor ?? '').replace(/[&<>"']/g, (c) => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
}

// O filtro superior é um único select combinando trilha + instituição
// (ex: "41:secretaria" = Trilha Saldo+ SEEDF) — a Pocket não tem
// separação por instituição hoje, só a Saldo+ precisa disso.
function lerFiltroSelecionado() {
    const [trilha, instituicao] = document.getElementById('filtro-select').value.split(':');
    return { trilha, instituicao };
}

// --- Regiões e limites geográficos do mapa ---
const REGIOES_MAPA = {
    brasil: { center: [-14.235, -51.9253], zoom: 4 },
    df: { center: [-15.7939, -47.8828], zoom: 10 },
    sp: { center: [-23.5505, -46.6333], zoom: 10 },
};
const INSTITUICAO_PARA_REGIAO = { todas: 'brasil', secretaria: 'df', cvp: 'sp' };

const LIMITES_BRASIL = [
    [-35.0, -75.0],
    [6.0, -32.0],
];

// --- Inicialização do Mapa (Leaflet.js) ---
function inicializarMapa() {
    if (!mapaGeografico) {
        mapaGeografico = L.map('mapa-escolas', {
            center: REGIOES_MAPA.brasil.center,
            zoom: REGIOES_MAPA.brasil.zoom,
            minZoom: 4,
            maxZoom: 12,
            maxBounds: LIMITES_BRASIL,
            maxBoundsViscosity: 1.0,
        });

        // CartoDB Positron (light_all) passou a exigir cadastro/API key
        // pra servir os tiles — sem ela, o CDN deles devolve um tile com
        // marca d'água "API KEY REQUIRED" no lugar do mapa. OSM padrão não
        // exige chave nenhuma.
        L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
            attribution: '© OpenStreetMap contributors',
            subdomains: 'abc',
            maxZoom: 19
        }).addTo(mapaGeografico);
    }
}

function focarRegiao(chave) {
    const regiao = REGIOES_MAPA[chave] || REGIOES_MAPA.brasil;
    // O mapa fica escondido nos cursos sem escola (CVP/ONGs). Se a página
    // abriu assim, ele tem tamanho 0x0 e o flyTo do Leaflet quebra
    // ("Invalid LatLng: NaN"); nesse caso posiciona direto, sem animação.
    mapaGeografico.invalidateSize({ animate: false });
    const { x, y } = mapaGeografico.getSize();
    if (x && y) {
        mapaGeografico.flyTo(regiao.center, regiao.zoom, { duration: 1.2 });
    } else {
        mapaGeografico.setView(regiao.center, regiao.zoom, { animate: false });
    }
}

function atualizarMapa(dadosEscolas, instituicaoId) {
    if (!mapaGeografico) return; // inicializarMapa() falhou — resto do dashboard segue sem mapa
    marcadoresMapa.forEach(m => mapaGeografico.removeLayer(m));
    marcadoresMapa = [];

    dadosEscolas.forEach(escola => {
        if (escola.lat && escola.lng) {
            const cor = escola.engajamento_pct > 70 ? TEAL : (escola.engajamento_pct > 40 ? ORANGE : PINK);

            const circle = L.circleMarker([escola.lat, escola.lng], {
                color: cor,
                fillColor: cor,
                fillOpacity: 0.75,
                weight: 2,
                radius: 9
            }).addTo(mapaGeografico);

            circle.bindPopup(`<b>${escapeHtml(escola.nome)}</b><br>Engajamento: ${fmtPct(escola.engajamento_pct)}`);
            marcadoresMapa.push(circle);
        }
    });

    // Só reenquadra na primeira carga de cada filtro de instituição —
    // se o usuário já deu zoom/pan no mapa manualmente, trocar de trilha
    // (que não afeta a região) não deveria "chutar" a visão dele de volta.
    if (atualizarMapa._ultimaInstituicao !== instituicaoId) {
        focarRegiao(INSTITUICAO_PARA_REGIAO[instituicaoId] || 'brasil');
        atualizarMapa._ultimaInstituicao = instituicaoId;
    }
}

function alternarEstadoVazio(idCanvas, temDado) {
    const canvas = document.getElementById(idCanvas);
    const vazio = document.getElementById(`empty-${idCanvas}`);
    if (canvas) canvas.hidden = !temDado;
    if (vazio) vazio.hidden = temDado;
}

// --- Renderização de Gráficos (Chart.js) ---
function renderizarGraficos(dadosModulos) {
    alternarEstadoVazio('cTrilhas', dadosModulos.length > 0);

    if (chartTrilhas) { chartTrilhas.destroy(); chartTrilhas = null; }

    const legendaModulos = document.getElementById('legenda-cTrilhas');
    if (legendaModulos) legendaModulos.innerHTML = '';

    if (dadosModulos.length) {
        // Ordem da trilha (1, 2, ... 20), não por quantidade — o nome já
        // vem com a posição na frente ("3. Dinheiro, e agora?").
        const posicao = m => parseInt(m.nome, 10) || Number.MAX_SAFE_INTEGER;
        const modulos = [...dadosModulos].sort((a, b) => posicao(a) - posicao(b));
        const totalModulos = modulos.reduce((soma, m) => soma + m.total_alunos, 0);
        const cores = modulos.map((_, i) => PALETA[i % PALETA.length]);

        chartTrilhas = new Chart(document.getElementById('cTrilhas'), {
            type: 'doughnut',
            data: {
                labels: modulos.map(m => m.nome),
                datasets: [{
                    data: modulos.map(m => m.total_alunos),
                    backgroundColor: cores,
                    borderWidth: 2,
                    borderColor: '#FFFFFF'
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    // Legenda em HTML (legenda-cTrilhas) em vez da do
                    // Chart.js: com os 20 módulos ela não cabia na altura
                    // do canvas e os últimos itens ficavam cortados.
                    legend: { display: false },
                    tooltip: {
                        callbacks: {
                            label(ctx) {
                                return `${ctx.label}: ${ctx.parsed} estudantes (${pctModulo(ctx.parsed, totalModulos)})`;
                            }
                        }
                    }
                }
            }
        });

        if (legendaModulos) {
            legendaModulos.innerHTML = modulos.map((m, i) => `
                <li data-cor="${cores[i]}">
                    <span class="legend-dot" style="background: ${cores[i]}"></span>
                    <span class="legenda-modulo-nome">${escapeHtml(m.nome)}</span>
                    <span class="legenda-modulo-valor">${m.total_alunos} · ${pctModulo(m.total_alunos, totalModulos)}</span>
                </li>`).join('');
        }
    }
}

// % de um módulo sobre o total de estudantes com módulo — "<1%" em vez de
// "0%" quando tem alguém, pra não parecer que o módulo está vazio.
function pctModulo(valor, total) {
    if (!total || !valor) return '0%';
    const pct = 100 * valor / total;
    return pct < 1 ? '<1%' : `${Math.round(pct)}%`;
}

// --- Renderização da Tabela de Turmas ---
// Lista completa da última carga do dashboard, guardada à parte pra
// filtrar por turma/escola no client sem precisar ir de novo na API
// (mesmo padrão de ALERTAS_ATUAIS/filtrarAlertas logo abaixo).
let TURMAS_ATUAIS = [];

function renderizarTabelaTurmas(turmas) {
    TURMAS_ATUAIS = turmas || [];
    const campoBusca = document.getElementById('busca-turmas');
    if (campoBusca) campoBusca.value = ''; // troca de filtro superior limpa a busca anterior
    renderizarLinhasTurmas(TURMAS_ATUAIS, '');
}

function renderizarLinhasTurmas(turmas, termoBusca) {
    const tbody = document.querySelector('#tabela-turmas tbody');
    tbody.innerHTML = '';

    if (!turmas.length) {
        const mensagem = termoBusca
            ? 'Nenhuma turma encontrada para essa busca.'
            : 'Nenhuma turma com dado disponível para esse filtro ainda.';
        tbody.innerHTML = `<tr><td colspan="6"><div class="empty-state">${escapeHtml(mensagem)}</div></td></tr>`;
        return;
    }

    turmas.forEach(t => {
        const tr = document.createElement('tr');
        tr.innerHTML = `
            <td style="font-weight: 700; color: ${NAVY};">${escapeHtml(t.nome)}</td>
            <td class="col-escola">${escapeHtml(t.escola)}</td>
            <td class="num">${fmtInt(t.total_alunos)}</td>
            <td class="num">${fmtInt(t.alunos_engajados)}</td>
            <td>
                <div class="progress-cel">
                    <div class="progress-track" style="width:100px;"><div class="progress-fill" style="width: ${t.progresso_medio}%;"></div></div>
                    <small class="num">${fmtPct(t.progresso_medio)}</small>
                </div>
            </td>
            <td><button class="btn-ver-alunos" data-turma="${escapeHtml(t.nome)}">Ver Estudantes</button></td>
        `;
        tbody.appendChild(tr);
    });
}

// Busca client-side por turma ou escola — mesma normalização (sem
// acento/maiúscula) usada no filtro de Alertas, pra achar "CEMAB" mesmo
// digitando "cemab" ou "Itapoa" sem o til.
function filtrarTurmas() {
    const termo = normalizarBusca(document.getElementById('busca-turmas').value.trim());
    if (!termo) {
        renderizarLinhasTurmas(TURMAS_ATUAIS, '');
        return;
    }
    const filtradas = TURMAS_ATUAIS.filter(t =>
        normalizarBusca(t.nome).includes(termo) || normalizarBusca(t.escola).includes(termo)
    );
    renderizarLinhasTurmas(filtradas, termo);
}

// --- Sistema de Alertas ---
let chartAlertasEscola = null;
let chartAlertasMotivo = null;

// escolasInfo vem da mesma resposta de /dashboard já carregada (tem o
// total de inscritos por escola) — usado só pra calcular o % em alerta
// de cada escola, casando pelo nome (mesma função get_school_display_name
// dos dois lados, então o nome sempre bate).
function renderizarResumoAlertasPorEscola(porEscola, escolasInfo) {
    const inscritosPorEscola = {};
    (escolasInfo || []).forEach(e => { inscritosPorEscola[e.nome] = e.inscritos; });

    const escolasOrdenadas = Object.entries(porEscola)
        .sort((a, b) => b[1].total_em_alerta - a[1].total_em_alerta);

    alternarEstadoVazio('cAlertasEscola', escolasOrdenadas.length > 0);
    if (chartAlertasEscola) { chartAlertasEscola.destroy(); chartAlertasEscola = null; }

    const elInsight = document.getElementById('insight-alertas-escola');
    const tbody = document.querySelector('#tabela-alertas-escola tbody');

    if (!escolasOrdenadas.length) {
        if (elInsight) elInsight.hidden = true;
        tbody.innerHTML = `<tr><td colspan="6"><div class="empty-state">Nenhum estudante em alerta para esse filtro — tudo em dia.</div></td></tr>`;
        return;
    }

    chartAlertasEscola = new Chart(document.getElementById('cAlertasEscola'), {
        type: 'bar',
        data: {
            labels: escolasOrdenadas.map(([nome]) => nome),
            datasets: [{
                data: escolasOrdenadas.map(([, r]) => r.total_em_alerta),
                backgroundColor: PINK,
                borderRadius: 8,
                maxBarThickness: 34,
            }]
        },
        options: {
            responsive: true, maintainAspectRatio: false,
            plugins: { legend: { display: false } },
            scales: { x: { grid: { display: false } }, y: { grid: { color: '#E4E6F0' }, beginAtZero: true } }
        }
    });

    // Insight dinâmico: a escola com mais estudantes em alerta, com o
    // motivo por extenso — nunca inventa número, só descreve o pior caso.
    const [piorNome, piorResumo] = escolasOrdenadas[0];
    const totalDaEscola = inscritosPorEscola[piorNome];
    const trechoTotal = totalDaEscola ? ` de ${fmtInt(totalDaEscola)} inscritos` : '';
    if (elInsight) {
        const oQue = document.body.classList.contains('sem-escola') ? 'o grupo' : 'a escola';
        elInsight.innerHTML = `<strong>${escapeHtml(piorNome)}</strong> é ${oQue} com mais alertas: ${fmtInt(piorResumo.total_em_alerta)}${trechoTotal} estudantes nunca acessaram ou estão sem acesso há mais de 10 dias.`;
        elInsight.hidden = false;
    }

    tbody.innerHTML = '';
    escolasOrdenadas.forEach(([nome, r]) => {
        const total = inscritosPorEscola[nome];
        const pct = total ? (100 * r.total_em_alerta / total) : null;
        const tr = document.createElement('tr');
        tr.innerHTML = `
            <td style="font-weight:700;color:${NAVY};">${escapeHtml(nome)}</td>
            <td class="num">${total !== undefined ? fmtInt(total) : '—'}</td>
            <td class="num">${fmtInt(r.total_em_alerta)}</td>
            <td class="num">${pct !== null ? fmtPct(pct) : '—'}</td>
            <td class="num">${fmtInt(r.nunca_acessou)}</td>
            <td class="num">${fmtInt(r.inativo_recente)}</td>
        `;
        tbody.appendChild(tr);
    });
}

function renderizarGraficoMotivoAlerta(totalNuncaAcessou, totalInativoRecente) {
    const temDado = (totalNuncaAcessou + totalInativoRecente) > 0;
    alternarEstadoVazio('cAlertasMotivo', temDado);
    if (chartAlertasMotivo) { chartAlertasMotivo.destroy(); chartAlertasMotivo = null; }
    if (!temDado) return;

    chartAlertasMotivo = new Chart(document.getElementById('cAlertasMotivo'), {
        type: 'doughnut',
        data: {
            labels: ['Nunca acessaram', 'Sem acesso há mais de 10 dias'],
            datasets: [{
                data: [totalNuncaAcessou, totalInativoRecente],
                backgroundColor: [PURPLE, ORANGE],
                borderWidth: 2, borderColor: '#FFFFFF',
            }]
        },
        options: {
            responsive: true, maintainAspectRatio: false,
            plugins: { legend: { position: 'bottom', labels: { boxWidth: 10, padding: 14 } } }
        }
    });
}

function renderizarLinhasAlertas(lista, termoBusca) {
    const tbody = document.querySelector('#tabela-alertas tbody');
    if (!lista.length) {
        const mensagem = termoBusca
            ? 'Nenhum estudante encontrado para essa busca.'
            : 'Nenhum estudante em alerta para esse filtro — tudo em dia.';
        tbody.innerHTML = `<tr><td colspan="5"><div class="empty-state">${escapeHtml(mensagem)}</div></td></tr>`;
        return;
    }

    tbody.innerHTML = '';
    lista.forEach(a => {
        const tr = document.createElement('tr');
        const rotuloInstituicao = a.instituicao === 'cvp' ? 'CVP' : 'Secretaria de Educação';
        tr.innerHTML = `
            <td style="font-weight:600;">${escapeHtml(a.nome)}</td>
            <td class="col-escola">${escapeHtml(a.escola)}</td>
            <td>${escapeHtml(a.turma)}</td>
            <td>${rotuloInstituicao}</td>
            <td><span class="pill-status pill-alerta">${escapeHtml(a.motivo_alerta)}</span></td>
        `;
        tbody.appendChild(tr);
    });
}

// Busca client-side (a lista já está toda carregada) por nome, escola ou
// turma — sem acento/maiúscula fazendo diferença, pra achar rápido mesmo
// digitando errado a acentuação.
function normalizarBusca(texto) {
    return String(texto ?? '').normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase();
}

function filtrarAlertas() {
    const termo = normalizarBusca(document.getElementById('busca-alertas').value.trim());
    if (!termo) {
        renderizarLinhasAlertas(ALERTAS_ATUAIS, '');
        return;
    }
    const filtrados = ALERTAS_ATUAIS.filter(a =>
        normalizarBusca(a.nome).includes(termo) ||
        normalizarBusca(a.escola).includes(termo) ||
        normalizarBusca(a.turma).includes(termo)
    );
    renderizarLinhasAlertas(filtrados, termo);
}

async function carregarAlertas(instituicaoId, escolasInfo) {
    const tbody = document.querySelector('#tabela-alertas tbody');
    const campoBusca = document.getElementById('busca-alertas');
    if (campoBusca) campoBusca.value = ''; // troca de filtro superior limpa a busca anterior
    try {
        const res = await fetchAutenticado(`${API_BASE}/alertas?instituicao=${instituicaoId}`);
        if (!res.ok) throw new Error(`Erro na API: ${res.status}`);
        const dados = await res.json();

        setKpi('alertas-total', `${fmtInt(dados.total_em_alerta)} estudante(s) em alerta`);

        const porEscola = dados.por_escola || {};
        renderizarResumoAlertasPorEscola(porEscola, escolasInfo);

        const totalNuncaAcessou = Object.values(porEscola).reduce((s, r) => s + r.nunca_acessou, 0);
        const totalInativoRecente = Object.values(porEscola).reduce((s, r) => s + r.inativo_recente, 0);
        renderizarGraficoMotivoAlerta(totalNuncaAcessou, totalInativoRecente);

        ALERTAS_ATUAIS = dados.alertas || [];
        renderizarLinhasAlertas(ALERTAS_ATUAIS, '');
    } catch (err) {
        console.error('Falha ao carregar Sistema de Alertas:', err);
        tbody.innerHTML = `<tr><td colspan="5"><div class="empty-state">Não foi possível carregar os alertas agora.</div></td></tr>`;
    }
}

// Usuários ativos na última semana não é por trilha (last_access é o
// último login na Ludos como um todo, não num curso específico).
async function carregarUsuariosAtivos(instituicaoId) {
    try {
        const res = await fetchAutenticado(`${API_BASE}/usuarios-ativos-semana?instituicao=${instituicaoId}`);
        if (!res.ok) throw new Error(`Erro na API: ${res.status}`);
        const dados = await res.json();

        setKpi('kpi-ativos-semana', fmtInt(dados.ativos_ultima_semana));
        setKpi('kpi-estudantes-ativos', fmtInt(dados.alunos_ativos));

        const elVariacao = document.getElementById('kpi-ativos-semana-variacao');
        if (elVariacao) {
            if (dados.variacao_pct === null || dados.variacao_pct === undefined) {
                elVariacao.textContent = '';
            } else {
                const sinal = dados.variacao_pct >= 0 ? '+' : '';
                elVariacao.textContent = `${sinal}${dados.variacao_pct}% vs. semana anterior`;
            }
        }

        renderizarGraficoAtivosEscola(dados.ranking_ativos_por_escola || []);
    } catch (err) {
        console.error('Falha ao carregar usuários ativos na última semana:', err);
    }
}

// Diferente do engajamento (progresso na trilha), esse conta
// quem já acessou a plataforma alguma vez — independe de trilha, então
// mostra escola que acabou de entrar e já tem estudante logando, mesmo
// que ninguém ali tenha começado o conteúdo da trilha ainda.
function renderizarGraficoAtivosEscola(ranking) {
    alternarEstadoVazio('cAtivosEscola', ranking.length > 0);
    if (chartAtivosEscola) { chartAtivosEscola.destroy(); chartAtivosEscola = null; }
    if (!ranking.length) return;

    chartAtivosEscola = new Chart(document.getElementById('cAtivosEscola'), {
        type: 'bar',
        data: {
            labels: ranking.map(r => r.escola),
            datasets: [{
                label: '% de Estudantes Ativos',
                data: ranking.map(r => r.ativos_pct),
                backgroundColor: ranking.map((_, i) => PALETA[i % PALETA.length]),
                borderRadius: 8,
                maxBarThickness: 42
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { display: false } },
            scales: {
                x: { grid: { display: false } },
                y: { grid: { color: '#E4E6F0' }, beginAtZero: true, max: 100 }
            }
        }
    });
}

// Engajamento por semana: estudantes com pelo menos uma atividade na
// trilha em cada semana. A semana atual ainda não fechou, então o último
// trecho da linha é tracejado e o ponto fica vazado — senão uma queda que
// é só "a semana ainda não acabou" parece queda real.
async function carregarEngajamentoSemanal(instituicaoId, trilhaId) {
    let semanas = [];
    try {
        const res = await fetchAutenticado(`${API_BASE}/engajamento-semanal?instituicao=${instituicaoId}&trilha=${trilhaId}`);
        if (!res.ok) throw new Error(`Erro na API: ${res.status}`);
        semanas = (await res.json()).semanas || [];
    } catch (err) {
        console.error('Falha ao carregar engajamento semanal:', err);
    }
    renderizarGraficoSemanal(semanas);
}

function renderizarGraficoSemanal(semanas) {
    alternarEstadoVazio('cEngajamentoSemanal', semanas.length > 0);
    if (chartSemanal) { chartSemanal.destroy(); chartSemanal = null; }

    const insight = document.getElementById('insight-semanal');
    if (insight) insight.hidden = true;
    if (!semanas.length) return;

    const rotulo = (s) => {
        const [, mes, dia] = s.inicio.split('-');
        return `${dia}/${mes}`;
    };
    const ultimaIdx = semanas.length - 1;
    const parcial = (i) => semanas[i].parcial;

    chartSemanal = new Chart(document.getElementById('cEngajamentoSemanal'), {
        type: 'line',
        data: {
            labels: semanas.map(s => `Sem. ${rotulo(s)}`),
            datasets: [{
                label: 'Estudantes engajados',
                data: semanas.map(s => s.estudantes),
                borderColor: TEAL,
                backgroundColor: TEAL,
                borderWidth: 2,
                tension: 0,
                pointRadius: 5,
                pointHoverRadius: 7,
                pointBorderWidth: 2,
                pointBorderColor: TEAL,
                pointBackgroundColor: semanas.map((_, i) => parcial(i) ? '#FFFFFF' : TEAL),
                segment: {
                    borderDash: ctx => parcial(ctx.p1DataIndex) ? [5, 4] : undefined,
                },
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            interaction: { mode: 'index', intersect: false },
            plugins: {
                legend: { display: false },
                tooltip: {
                    callbacks: {
                        title: items => {
                            const s = semanas[items[0].dataIndex];
                            const fim = new Date(`${s.inicio}T12:00:00`);
                            fim.setDate(fim.getDate() + 6);
                            const fimTxt = fim.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' });
                            return `Semana ${rotulo(s)} a ${fimTxt}${s.parcial ? ' (em andamento)' : ''}`;
                        },
                        label: item => `${fmtInt(item.raw)} estudantes engajados`,
                        afterLabel: item => `${fmtInt(semanas[item.dataIndex].atividades)} atividades feitas`,
                    }
                }
            },
            scales: {
                // offset: meia semana de folga nas pontas, pra o primeiro/último rótulo não cortar.
                x: { grid: { display: false }, offset: true },
                y: { grid: { color: '#E4E6F0' }, beginAtZero: true, ticks: { precision: 0 } }
            }
        }
    });

    // Frase curta comparando a última semana FECHADA com a anterior — a
    // semana em andamento não entra na comparação, só é citada.
    if (!insight) return;
    const fechadas = semanas.filter(s => !s.parcial);
    const partes = [];
    if (fechadas.length >= 2) {
        const atual = fechadas[fechadas.length - 1], anterior = fechadas[fechadas.length - 2];
        let comp = '';
        if (anterior.estudantes > 0) {
            const v = Math.round(100 * (atual.estudantes - anterior.estudantes) / anterior.estudantes);
            comp = ` (${v >= 0 ? '+' : ''}${v}% vs. semana anterior)`;
        }
        partes.push(`Última semana fechada (${rotulo(atual)}): ${fmtInt(atual.estudantes)} estudantes engajados${comp}.`);
    }
    const pico = semanas.reduce((a, b) => (b.estudantes > a.estudantes ? b : a));
    const ultimaFechada = fechadas[fechadas.length - 1];
    if (fechadas.length < 2 || pico !== ultimaFechada) partes.push(`Semana com mais engajamento: ${rotulo(pico)}, com ${fmtInt(pico.estudantes)} estudantes.`);
    if (parcial(ultimaIdx)) {
        partes.push(`Semana atual (${rotulo(semanas[ultimaIdx])}, em andamento): ${fmtInt(semanas[ultimaIdx].estudantes)} até agora.`);
    }
    insight.textContent = partes.join(' ');
    insight.hidden = false;
}

// Cursos sem estrutura de escola: a Trilha Pocket (id 43, só uma turma de
// teste hoje) e os cursos do CVP (45 = CVP 46, 46 = ONGs — ver
// app/institutions.py:CURSOS). Ranking por escola e mapa não fazem sentido
// pra eles; escondemos e deixamos a Visão Geral só com os indicadores
// gerais e a distribuição por módulo.
const TRILHAS_CVP = ['45', '46'];

function aplicarModoTrilha(trilhaId) {
    const ehPocket = trilhaId === '43' || TRILHAS_CVP.includes(trilhaId);
    // CVP: além de esconder as seções, some a coluna "Escola" das tabelas
    // e os títulos que falam em escola passam a falar em grupo — o texto
    // do CVP fica em data-rotulo-cvp, o original é guardado pra voltar.
    const ehCvp = TRILHAS_CVP.includes(trilhaId);
    document.body.classList.toggle('sem-escola', ehCvp);
    document.querySelectorAll('[data-rotulo-cvp]').forEach(el => {
        if (el.dataset.rotuloOriginal === undefined) el.dataset.rotuloOriginal = el.textContent;
        el.textContent = ehCvp ? el.dataset.rotuloCvp : el.dataset.rotuloOriginal;
    });
    const cardEscolas = document.getElementById('kpi-card-escolas');
    const secaoAtivosEscola = document.getElementById('secao-ativos-escola');
    const secaoMapa = document.getElementById('secao-mapa');
    if (cardEscolas) cardEscolas.hidden = ehPocket;
    if (secaoAtivosEscola) secaoAtivosEscola.hidden = ehPocket;
    if (secaoMapa) secaoMapa.hidden = ehPocket;
}

// "Atualizado em 01/10 às 17:19" no topo — data do lote de dados que está
// na tela (vem do backend), não a hora em que a página foi aberta. Sem
// isso não dá pra saber se um número parado é de hoje ou está velho.
function mostrarAtualizadoEm(isoData) {
    const el = document.getElementById('atualizado-em');
    if (!el) return;
    if (!isoData) {
        el.textContent = 'sem dados sincronizados';
        return;
    }
    const d = new Date(isoData);
    const fuso = { timeZone: 'America/Sao_Paulo' };
    const data = d.toLocaleDateString('pt-BR', { ...fuso, day: '2-digit', month: '2-digit' });
    const hora = d.toLocaleTimeString('pt-BR', { ...fuso, hour: '2-digit', minute: '2-digit' });
    el.textContent = `atualizado em ${data} às ${hora}`;
    el.title = d.toLocaleString('pt-BR', fuso);
}

// --- Função Principal: Buscar e Atualizar o Dashboard ---
async function carregarDashboard(instituicaoId, trilhaId) {
    aplicarModoTrilha(trilhaId);

    // Isolado do try principal: se o Leaflet falhar por qualquer motivo
    // (ex: instabilidade no CDN), isso não pode derrubar a atualização
    // dos KPIs/tabelas/gráficos, que não dependem do mapa.
    try {
        inicializarMapa();
    } catch (err) {
        console.error('Falha ao inicializar o mapa:', err);
    }

    try {
        const res = await fetchAutenticado(`${API_BASE}/dashboard?instituicao=${instituicaoId}&trilha=${trilhaId}`);

        if (!res.ok) {
            throw new Error(`Erro na API: ${res.status}`);
        }

        const dados = await res.json();

        mostrarAtualizadoEm(dados.atualizado_em);
        carregarUsuariosAtivos(instituicaoId);
        carregarEngajamentoSemanal(instituicaoId, trilhaId);
        // % em alerta precisa do total de inscritos por agrupamento: escola
        // na SEEDF, grupo/turma no CVP (que não tem escola).
        const inscritosPorAgrupamento = TRILHAS_CVP.includes(trilhaId)
            ? (dados.turmas || []).map(t => ({ nome: t.nome, inscritos: t.total_alunos }))
            : dados.escolas;
        carregarAlertas(instituicaoId, inscritosPorAgrupamento);

        setKpi('kpi-escolas', fmtInt(dados.kpis.escolas));
        setKpi('kpi-turmas', fmtInt((dados.turmas || []).length));
        setKpi('kpi-inscritos', fmtInt(dados.kpis.inscritos));
        setKpi('kpi-engajados', fmtInt(dados.kpis.engajados));
        setKpi('kpi-taxa-engajamento', fmtPct(dados.kpis.taxa_engajamento));
        setKpi('kpi-taxa-retencao', fmtPct(dados.kpis.taxa_retencao));
        setKpi('kpi-pontuacao-media', fmtInt(dados.kpis.pontuacao_media));

        const destaque = dados.destaque || {};
        setKpi('destaque-inscritos', destaque.escola_mais_inscritos || '—');
        setKpi('destaque-engajados', destaque.escola_mais_engajados || '—');
        setKpi('destaque-modulo', destaque.modulo_destaque || '—');

        // Isolado: erro no mapa não pode impedir o gráfico e a tabela abaixo.
        try {
            atualizarMapa(dados.escolas, instituicaoId);
        } catch (err) {
            console.error('Falha ao atualizar o mapa:', err);
        }
        renderizarGraficos(dados.modulos);
        renderizarTabelaTurmas(dados.turmas);

    } catch (err) {
        console.error('Falha ao carregar dados reais do backend:', err);
    }
}

// --- Modal: Relatório detalhado por turma ---
function abrirModalTurma(nomeTurma) {
    const modal = document.getElementById('modal-turma');
    modal.hidden = false;

    document.getElementById('modal-turma-nome').textContent = nomeTurma;
    document.getElementById('modal-turma-escola').textContent = 'Carregando...';
    document.getElementById('modal-resumo').innerHTML = '';
    document.querySelector('#tabela-alunos-turma tbody').innerHTML =
        '<tr><td colspan="4">Carregando estudantes...</td></tr>';

    const { trilha: trilhaId } = lerFiltroSelecionado();
    const params = `nome=${encodeURIComponent(nomeTurma)}&trilha=${encodeURIComponent(trilhaId)}`;

    // Botões (não <a href>: um link puro não consegue mandar o header de
    // autenticação) — busca autenticada como blob e aciona o download.
    const btnPdf = document.getElementById('modal-baixar-pdf');
    const btnExcel = document.getElementById('modal-baixar-excel');
    btnPdf.onclick = () => baixarArquivoAutenticado(`${API_BASE}/turma/relatorio/pdf?${params}`, `relatorio-${nomeTurma}.pdf`);
    btnExcel.onclick = () => baixarArquivoAutenticado(`${API_BASE}/turma/relatorio/excel?${params}`, `relatorio-${nomeTurma}.xlsx`);

    fetchAutenticado(`${API_BASE}/turma/relatorio?${params}`)
        .then(res => {
            if (!res.ok) throw new Error(`Erro na API: ${res.status}`);
            return res.json();
        })
        .then(dados => {
            document.getElementById('modal-turma-escola').textContent =
                dados.escola ? `${dados.escola} · ${dados.trilha}` : (dados.trilha || '—');
            document.getElementById('modal-resumo').innerHTML = `
                <span><strong>${fmtInt(dados.total_alunos)}</strong>estudantes</span>
                <span><strong>${fmtInt(dados.engajados)}</strong>engajados</span>
                <span><strong>${fmtInt(dados.concluintes)}</strong>concluintes</span>
            `;

            const tbody = document.querySelector('#tabela-alunos-turma tbody');
            tbody.innerHTML = '';

            if (!dados.alunos.length) {
                tbody.innerHTML = `
                    <tr>
                        <td colspan="6">
                            <div class="empty-state">Nenhum estudante encontrado nesta turma.</div>
                        </td>
                    </tr>`;
                return;
            }

            dados.alunos.forEach(a => {
                const tr = document.createElement('tr');
                tr.innerHTML = `
                    <td style="font-weight: 700; color: ${ORANGE};">${a.posicao_na_turma}º</td>
                    <td style="font-weight: 600;">${escapeHtml(a.nome)}</td>
                    <td>${escapeHtml(a.login)}</td>
                    <td>
                        <div class="progress-cel">
                            <div class="progress-track" style="width:80px;"><div class="progress-fill" style="width:${a.progresso_pct}%;"></div></div>
                            <small class="num">${fmtPct(a.progresso_pct)}</small>
                        </div>
                    </td>
                    <td>${escapeHtml(a.modulo)}</td>
                    <td>${escapeHtml(a.status)}</td>
                `;
                tbody.appendChild(tr);
            });
        })
        .catch(err => {
            document.getElementById('modal-turma-escola').textContent = 'Não foi possível carregar os dados.';
            document.querySelector('#tabela-alunos-turma tbody').innerHTML = '';
            console.error('Falha ao carregar relatório da turma:', err);
        });
}

function fecharModalTurma() {
    document.getElementById('modal-turma').hidden = true;
}

// ============================================================
// Aba 5 · Uso da Plataforma (Google Analytics 4)
// Dado agregado do site, não depende do filtro de trilha — por isso só
// carrega quando a aba é aberta (e quando o período muda), não junto
// com carregarDashboard.
// ============================================================
let chartUsoSerie = null;
let chartUsoDispositivos = null;
let chartUsoNovosRecorrentes = null;
let usoCarregado = false;
let usoColetaInicio = null; // vem do backend na primeira resposta
let usoUltimoPeriodo = null; // período que está na tela (vem do backend)

const NOMES_DISPOSITIVO = { desktop: 'Computador', mobile: 'Celular', tablet: 'Tablet' };
const DIAS_CURTOS = ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom'];
// Eventos automáticos da tag do GA4 — os que não estão aqui aparecem só pelo nome.
const DESCRICAO_EVENTOS = {
    page_view: 'Abriu uma página',
    session_start: 'Começou uma visita',
    first_visit: 'Primeiro acesso naquele aparelho',
    user_engagement: 'Ficou com a página em primeiro plano',
    scroll: 'Rolou a página até o fim',
    click: 'Clicou em link para fora do site',
    form_start: 'Começou a preencher um formulário',
    form_submit: 'Enviou um formulário',
    file_download: 'Baixou um arquivo',
    video_start: 'Começou um vídeo',
    video_progress: 'Assistiu parte de um vídeo',
    video_complete: 'Terminou um vídeo',
};

function isoLocal(d) {
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function rotuloData(iso) {
    const [, mes, dia] = iso.split('-');
    return `${dia}/${mes}`;
}

function periodoUsoSelecionado() {
    const escolha = document.getElementById('uso-periodo').value;
    if (escolha === 'custom') {
        return { inicio: document.getElementById('uso-inicio').value, fim: document.getElementById('uso-fim').value };
    }
    const fim = new Date();
    if (escolha === 'tudo') return { inicio: usoColetaInicio || '', fim: isoLocal(fim) };
    const inicio = new Date();
    inicio.setDate(inicio.getDate() - (Number(escolha) - 1));
    return { inicio: isoLocal(inicio), fim: isoLocal(fim) };
}

async function carregarUsoPlataforma() {
    const { inicio, fim } = periodoUsoSelecionado();
    const aviso = document.getElementById('uso-aviso');
    const carregando = document.getElementById('uso-carregando');
    if (inicio && fim && inicio > fim) {
        aviso.textContent = 'A data inicial precisa ser antes da final.';
        aviso.hidden = false;
        return;
    }
    const params = new URLSearchParams({ agrupamento: document.getElementById('uso-agrupamento').value });
    if (inicio) params.set('inicio', inicio);
    if (fim) params.set('fim', fim);

    carregando.hidden = false;
    aviso.hidden = true;
    try {
        const res = await fetchAutenticado(`${API_BASE}/uso-plataforma?${params}`);
        if (!res.ok) {
            const corpo = await res.json().catch(() => ({}));
            throw new Error(typeof corpo.detail === 'string' ? corpo.detail : `Erro na API: ${res.status}`);
        }
        const dados = await res.json();
        usoCarregado = true;
        usoColetaInicio = dados.coleta_inicio;
        usoUltimoPeriodo = dados.periodo;
        renderizarUsoPlataforma(dados);
    } catch (err) {
        console.error('Falha ao carregar uso da plataforma:', err);
        aviso.textContent = `Não foi possível carregar os dados do GA4: ${err.message}`;
        aviso.hidden = false;
    } finally {
        carregando.hidden = true;
    }
}

function renderizarUsoPlataforma(dados) {
    mostrarStatusSyncUso(dados);
    renderizarKpisUso(dados.resumo, dados.comparacao);
    renderizarSerieUso(dados.serie || []);
    renderizarDispositivosUso(dados.dispositivos || []);
    renderizarNovosRecorrentesUso(dados.novos_recorrentes_semana || []);
    renderizarHeatmapUso(dados.horarios_pico || []);
    renderizarTelasUso(dados.telas || []);
    renderizarEventosUso(dados.eventos || []);
}

// Status da sincronização + aviso quando a tag parou de mandar dado: sem
// isso, uma aba vazia parece "ninguém usou" quando na verdade é coleta parada.
function mostrarStatusSyncUso(dados) {
    const syncEl = document.getElementById('uso-sync');
    const aviso = document.getElementById('uso-aviso');
    const sync = dados.sincronizacao;
    const fuso = { timeZone: 'America/Sao_Paulo' };
    const partesAviso = [];

    if (!sync) {
        syncEl.textContent = 'GA4 ainda não sincronizado';
    } else {
        const quando = new Date(sync.finalizado_em || sync.iniciado_em);
        const txt = `${quando.toLocaleDateString('pt-BR', { ...fuso, day: '2-digit', month: '2-digit' })} às ${quando.toLocaleTimeString('pt-BR', { ...fuso, hour: '2-digit', minute: '2-digit' })}`;
        syncEl.textContent = `Última sincronização com o GA4: ${txt}${sync.status === 'sucesso' ? '' : ` (${sync.status})`}`;
        if (sync.status === 'erro') {
            partesAviso.push(`A última sincronização com o GA4 falhou${sync.erro ? `: ${sync.erro}` : ' — um administrador consegue ver o motivo'}. Os números abaixo são da última vez que deu certo.`);
        }
    }

    const ultimo = dados.ultimo_dia_com_dados;
    if (!ultimo) {
        partesAviso.push('O GA4 ainda não registrou nenhum acesso ao site.');
    } else {
        const dias = Math.floor((new Date(`${isoLocal(new Date())}T12:00:00`) - new Date(`${ultimo}T12:00:00`)) / 86400000);
        if (dias > 2) {
            partesAviso.push(`O GA4 não registra nenhum acesso desde ${rotuloData(ultimo)} (${dias} dias). Os estudantes continuam acessando pela Ludos, então provavelmente a tag do GA4 no site parou de coletar — os números desta aba ficam vazios até ela voltar.`);
        }
    }
    if (partesAviso.length) {
        aviso.textContent = partesAviso.join(' ');
        aviso.hidden = false;
    }
}

function textoComparacao(atual, anterior) {
    if (anterior === undefined || anterior === null) return '';
    if (!anterior) return atual ? 'antes: 0' : 'igual ao período anterior';
    const v = Math.round(100 * (atual - anterior) / anterior);
    return `${v >= 0 ? '+' : ''}${v}% vs. período anterior`;
}

function renderizarKpisUso(resumo, comparacao) {
    const fmtDec = (n) => (n || 0).toLocaleString('pt-BR', { maximumFractionDigits: 1 });
    const kpis = [
        ['usuarios', 'usuarios_dia', fmtInt],
        ['media', 'media_usuarios_por_dia', fmtDec],
        ['novos', 'novos_usuarios', fmtInt],
        ['sessoes', 'sessoes', fmtInt],
        ['visualizacoes', 'visualizacoes', fmtInt],
        ['tempo', 'tempo_engajado_medio_sessao_min', (n) => `${fmtDec(n)} min`],
    ];
    kpis.forEach(([id, campo, fmt]) => {
        setKpi(`kpi-uso-${id}`, fmt(resumo[campo]));
        setKpi(`kpi-uso-${id}-var`, comparacao ? textoComparacao(resumo[campo], comparacao[campo]) : 'sem período anterior com coleta');
    });
}

function renderizarSerieUso(serie) {
    const temDado = serie.some(s => s.usuarios_dia > 0 || s.sessoes > 0);
    alternarEstadoVazio('cUsoSerie', temDado);
    if (chartUsoSerie) { chartUsoSerie.destroy(); chartUsoSerie = null; }
    if (!temDado) return;

    const agrupamento = document.getElementById('uso-agrupamento').value;
    const rotulo = (s) => agrupamento === 'mes'
        ? new Date(`${s.inicio}T12:00:00`).toLocaleDateString('pt-BR', { month: 'short', year: '2-digit' })
        : (agrupamento === 'semana' ? `Sem. ${rotuloData(s.inicio)}` : rotuloData(s.inicio));
    const parcial = (i) => serie[i].parcial;
    const linha = (label, campo, cor) => ({
        label, data: serie.map(s => s[campo]), borderColor: cor, backgroundColor: cor,
        borderWidth: 2, tension: 0, pointRadius: serie.length > 45 ? 0 : 3, pointHoverRadius: 6,
        pointBackgroundColor: serie.map((_, i) => parcial(i) ? '#FFFFFF' : cor), pointBorderColor: cor,
        segment: { borderDash: ctx => parcial(ctx.p1DataIndex) ? [5, 4] : undefined },
    });

    chartUsoSerie = new Chart(document.getElementById('cUsoSerie'), {
        type: 'line',
        data: {
            labels: serie.map(rotulo),
            datasets: [linha('Usuários-dia', 'usuarios_dia', TEAL), linha('Sessões', 'sessoes', ORANGE)],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            interaction: { mode: 'index', intersect: false },
            plugins: {
                legend: { position: 'bottom', labels: { usePointStyle: true, boxWidth: 8 } },
                tooltip: {
                    callbacks: {
                        title: items => `${items[0].label}${serie[items[0].dataIndex].parcial ? ' (em andamento)' : ''}`,
                        afterBody: items => {
                            const s = serie[items[0].dataIndex];
                            return [`Novos usuários: ${fmtInt(s.novos_usuarios)}`, `Páginas vistas: ${fmtInt(s.visualizacoes)}`];
                        },
                    },
                },
            },
            scales: {
                x: { grid: { display: false }, offset: true },
                y: { grid: { color: '#E4E6F0' }, beginAtZero: true, ticks: { precision: 0 } },
            },
        },
    });
}

function renderizarDispositivosUso(dispositivos) {
    alternarEstadoVazio('cUsoDispositivos', dispositivos.length > 0);
    if (chartUsoDispositivos) { chartUsoDispositivos.destroy(); chartUsoDispositivos = null; }
    if (!dispositivos.length) return;
    chartUsoDispositivos = new Chart(document.getElementById('cUsoDispositivos'), {
        type: 'doughnut',
        data: {
            labels: dispositivos.map(d => NOMES_DISPOSITIVO[d.dispositivo] || d.dispositivo),
            datasets: [{ data: dispositivos.map(d => d.sessoes), backgroundColor: [TEAL, ORANGE, PURPLE, PINK], borderWidth: 0 }],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            cutout: '62%',
            plugins: {
                legend: { position: 'bottom', labels: { usePointStyle: true, boxWidth: 8 } },
                tooltip: {
                    callbacks: {
                        label: item => {
                            const d = dispositivos[item.dataIndex];
                            return `${fmtInt(d.sessoes)} sessões (${fmtPct(d.percentual_sessoes)}) · ${d.tempo_engajado_medio_sessao_min} min/sessão`;
                        },
                    },
                },
            },
        },
    });
}

function renderizarNovosRecorrentesUso(semanas) {
    const temDado = semanas.some(s => s.novos > 0 || s.recorrentes > 0);
    alternarEstadoVazio('cUsoNovosRecorrentes', temDado);
    if (chartUsoNovosRecorrentes) { chartUsoNovosRecorrentes.destroy(); chartUsoNovosRecorrentes = null; }
    if (!temDado) return;
    chartUsoNovosRecorrentes = new Chart(document.getElementById('cUsoNovosRecorrentes'), {
        type: 'bar',
        data: {
            labels: semanas.map(s => `Sem. ${rotuloData(s.semana_inicio)}`),
            datasets: [
                { label: 'Novos', data: semanas.map(s => s.novos), backgroundColor: ORANGE, borderRadius: 6, maxBarThickness: 42 },
                { label: 'Recorrentes', data: semanas.map(s => s.recorrentes), backgroundColor: NAVY, borderRadius: 6, maxBarThickness: 42 },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { position: 'bottom', labels: { usePointStyle: true, boxWidth: 8 } } },
            scales: {
                x: { stacked: true, grid: { display: false } },
                y: { stacked: true, grid: { color: '#E4E6F0' }, beginAtZero: true, ticks: { precision: 0 } },
            },
        },
    });
}

function renderizarHeatmapUso(celulas) {
    const tabela = document.getElementById('uso-heatmap');
    const maximo = Math.max(0, ...celulas.map(c => c.sessoes));
    document.getElementById('uso-heatmap-wrap').hidden = maximo === 0;
    document.getElementById('empty-uso-heatmap').hidden = maximo > 0;
    if (!maximo) { tabela.innerHTML = ''; return; }

    const grade = {};
    celulas.forEach(c => { grade[`${c.dia_semana_idx}-${c.hora}`] = c; });
    let html = '<thead><tr><th></th>' + Array.from({ length: 24 }, (_, h) => `<th>${h}h</th>`).join('') + '</tr></thead><tbody>';
    DIAS_CURTOS.forEach((dia, d) => {
        html += `<tr><th>${dia}</th>`;
        for (let h = 0; h < 24; h++) {
            const c = grade[`${d}-${h}`] || { sessoes: 0, usuarios: 0 };
            const intensidade = c.sessoes / maximo;
            const fundo = c.sessoes ? `rgba(0, 180, 170, ${0.15 + 0.85 * intensidade})` : 'var(--surface-2)';
            const cor = intensidade > 0.55 ? '#fff' : 'var(--ink)';
            html += `<td style="background:${fundo};color:${cor}" title="${dia} ${h}h: ${fmtInt(c.sessoes)} sessões, ${fmtInt(c.usuarios)} usuários-dia">${c.sessoes || ''}</td>`;
        }
        html += '</tr>';
    });
    tabela.innerHTML = html + '</tbody>';
}

function preencherTabela(idTabela, linhasHtml, colunas, textoVazio) {
    const tbody = document.querySelector(`#${idTabela} tbody`);
    tbody.innerHTML = linhasHtml.length
        ? linhasHtml.join('')
        : `<tr><td colspan="${colunas}" class="empty-state">${textoVazio}</td></tr>`;
}

function renderizarTelasUso(telas) {
    preencherTabela('tabela-uso-telas', telas.map(t => `
        <tr>
            <td>${escapeHtml(t.tela)}</td>
            <td class="num">${fmtInt(t.visualizacoes)}</td>
            <td class="num">${fmtInt(t.usuarios)}</td>
            <td class="num">${t.tempo_total_min.toLocaleString('pt-BR')} min</td>
            <td class="num">${t.tempo_medio_por_visualizacao_seg.toLocaleString('pt-BR')} s</td>
        </tr>`), 5, 'Nenhuma tela visualizada nesse período.');
}

function renderizarEventosUso(eventos) {
    preencherTabela('tabela-uso-eventos', eventos.map(e => `
        <tr>
            <td><code>${escapeHtml(e.evento)}</code></td>
            <td>${escapeHtml(DESCRICAO_EVENTOS[e.evento] || '—')}</td>
            <td class="num">${fmtInt(e.eventos)}</td>
            <td class="num">${fmtInt(e.usuarios_dia)}</td>
        </tr>`), 4, 'Nenhum evento registrado nesse período.');
}

// --- Abas ---
function ativarAba(nomePagina) {
    document.querySelectorAll('.aba-btn').forEach(b => {
        const ativa = b.dataset.pagina === nomePagina;
        b.classList.toggle('ativa', ativa);
        b.setAttribute('aria-selected', ativa ? 'true' : 'false');
    });
    document.querySelectorAll('.pagina').forEach(p => p.classList.remove('ativa'));
    const alvo = document.getElementById('pg-' + nomePagina);
    if (alvo) alvo.classList.add('ativa');
    if (nomePagina === 'uso' && !usoCarregado) carregarUsoPlataforma();
    if (nomePagina === 'enquetes') carregarEnquetes(lerFiltroSelecionado().trilha);
}

// --- Aba 6 · Enquetes T0 × T1 ---
// Resultado AGREGADO do Formulário Inicial (T0) e do Final (T1), calculado a
// partir da planilha de enquetes exportada da Ludos (a API não tem endpoint
// de enquetes) por scripts/premiacao/enquetes_t0_t1.py --gravar.
let chartEnqComparacao = null;
let chartEnqGuarda = null;
let enqTrilhaNaTela = null;
const COR_T0 = '#A7B0C8';

function abaEnquetesAtiva() {
    return document.getElementById('pg-enquetes')?.classList.contains('ativa');
}

async function carregarEnquetes(trilhaId) {
    if (enqTrilhaNaTela === trilhaId) return;
    const carregando = document.getElementById('enq-carregando');
    const vazio = document.getElementById('enq-vazio');
    const conteudo = document.getElementById('enq-conteudo');
    carregando.hidden = false; vazio.hidden = true; conteudo.hidden = true;
    document.getElementById('enq-fonte').textContent = '';
    try {
        const res = await fetchAutenticado(`${API_BASE}/enquetes-t0-t1?trilha=${encodeURIComponent(trilhaId)}`);
        if (!res.ok) throw new Error(`Erro na API: ${res.status}`);
        const dados = await res.json();
        enqTrilhaNaTela = trilhaId;
        if (!dados.disponivel) { vazio.hidden = false; return; }
        conteudo.hidden = false;
        renderizarEnquetes(dados);
    } catch (err) {
        console.error('Falha ao carregar enquetes:', err);
        vazio.hidden = false;
    } finally {
        carregando.hidden = true;
    }
}

function fmtVariacao(pp) {
    if (pp === null || pp === undefined) return '—';
    const cor = pp > 0 ? 'var(--good)' : (pp < 0 ? '#DC2626' : 'var(--muted)');
    const sinal = pp > 0 ? '+' : '';
    return `<span style="color:${cor};font-weight:700">${sinal}${pp.toFixed(0)} p.p.</span>`;
}

function textoRespostas(item) {
    return item.respostas
        .map(r => `${escapeHtml(r.alternativa)}: <strong>${r.n}</strong> (${Math.round(100 * r.n / item.n)}%)`)
        .join(' · ');
}

function renderizarEnquetes(d) {
    const resp = d.respondentes || {};
    if (d.exportado_em) {
        const dt = new Date(d.exportado_em);
        document.getElementById('enq-fonte').textContent =
            `Planilha exportada em ${dt.toLocaleDateString('pt-BR')} às ${dt.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })}.`;
    }
    const aviso = document.getElementById('enq-aviso-base');
    aviso.hidden = (resp.pareados || 0) >= 10;
    aviso.innerHTML = `<strong>Base pequena:</strong> só ${fmtInt(resp.pareados)} estudante(s) responderam os dois formulários. ` +
        'As variações mostram tendência, não um resultado estatístico — leia junto com o número de estudantes.';

    const comp = d.comparacao || [];
    const melhoraram = comp.filter(c => c.pareado.n && c.pareado.t1_favoravel_pct > c.pareado.t0_favoravel_pct).length;
    setKpi('kpi-enq-t0', fmtInt(resp.t0));
    setKpi('kpi-enq-t1', fmtInt(resp.t1));
    setKpi('kpi-enq-pares', fmtInt(resp.pareados));
    setKpi('kpi-enq-melhoraram', `${melhoraram} de ${comp.length}`);

    // Gráfico principal: % favorável T0 × T1 (pareado)
    if (chartEnqComparacao) chartEnqComparacao.destroy();
    chartEnqComparacao = new Chart(document.getElementById('cEnqComparacao'), {
        type: 'bar',
        data: {
            labels: comp.map(c => c.rotulo),
            datasets: [
                { label: 'T0 · início', data: comp.map(c => c.pareado.t0_favoravel_pct), backgroundColor: COR_T0, borderRadius: 4, barPercentage: 0.8, categoryPercentage: 0.7 },
                { label: 'T1 · fim', data: comp.map(c => c.pareado.t1_favoravel_pct), backgroundColor: TEAL, borderRadius: 4, barPercentage: 0.8, categoryPercentage: 0.7 },
            ],
        },
        options: {
            indexAxis: 'y', responsive: true, maintainAspectRatio: false,
            scales: { x: { min: 0, max: 100, ticks: { callback: v => v + '%' } }, y: { grid: { display: false } } },
            plugins: {
                legend: { position: 'top', align: 'end' },
                tooltip: {
                    callbacks: {
                        label: ctx => {
                            const c = comp[ctx.dataIndex];
                            const media = ctx.datasetIndex === 0 ? c.pareado.t0_media : c.pareado.t1_media;
                            return `${ctx.dataset.label}: ${ctx.parsed.x.toFixed(0)}% favorável · média ${media.toFixed(2).replace('.', ',')} (n=${c.pareado.n})`;
                        },
                    },
                },
            },
        },
    });

    const fav = (bloco) => bloco && bloco.n
        ? `${bloco.favoravel_pct.toFixed(0)}% · ${bloco.media.toFixed(2).replace('.', ',')} <span style="color:var(--muted)">(n=${bloco.n})</span>`
        : '—';
    preencherTabela('tabela-enq-indicadores', comp.map(c => {
        const p = c.pareado;
        const t0p = p.n ? `${p.t0_favoravel_pct.toFixed(0)}% · ${p.t0_media.toFixed(2).replace('.', ',')}` : '—';
        const t1p = p.n ? `${p.t1_favoravel_pct.toFixed(0)}% · ${p.t1_media.toFixed(2).replace('.', ',')}` : '—';
        return `<tr>
            <td style="font-weight:600">${escapeHtml(c.rotulo)}</td>
            <td class="num">${fav(c.t0)}</td>
            <td class="num">${t0p}</td>
            <td class="num" style="font-weight:700">${t1p}</td>
            <td class="num">${p.n ? fmtVariacao(p.t1_favoravel_pct - p.t0_favoravel_pct) : '—'}</td>
            <td class="num">${p.n ? `${p.melhorou} · ${p.manteve} · ${p.piorou}` : '—'}</td>
        </tr>`;
    }), 6, 'Sem perguntas comparáveis.');

    // Quanto guarda por mês (pareado)
    const g = d.guarda_mes || { categorias: [] };
    if (chartEnqGuarda) chartEnqGuarda.destroy();
    chartEnqGuarda = new Chart(document.getElementById('cEnqGuarda'), {
        type: 'bar',
        data: {
            labels: g.categorias,
            datasets: [
                { label: 'T0 · início', data: g.pareado_t0, backgroundColor: COR_T0, borderRadius: 4 },
                { label: 'T1 · fim', data: g.pareado_t1, backgroundColor: TEAL, borderRadius: 4 },
            ],
        },
        options: {
            responsive: true,
            scales: { y: { beginAtZero: true, ticks: { precision: 0 } }, x: { grid: { display: false } } },
            plugins: { legend: { position: 'top', align: 'end' } },
        },
    });

    preencherTabela('tabela-enq-percepcao', (d.percepcao_t1 || []).map(item =>
        `<tr><td style="font-weight:600">${escapeHtml(item.pergunta)}</td><td>${textoRespostas(item)}</td></tr>`
    ), 2, 'Sem perguntas de percepção.');
    preencherTabela('tabela-enq-perfil', (d.perfil_t0 || []).map(item =>
        `<tr><td style="font-weight:600">${escapeHtml(item.pergunta)}</td><td>${textoRespostas(item)}</td></tr>`
    ), 2, 'Sem perguntas de perfil.');
}

// Preenche o cabeçalho com quem está logado e liga o botão de sair.
// O redirect pra login em caso de sessão ausente já rodou no topo do
// arquivo (AUTH_ATUAL) — aqui é só exibição.
function exibirUsuarioLogado() {
    const auth = lerAuth();
    if (!auth) return;

    const PAPEL_LABEL = { admin: 'Administrador', gestor: 'Gestor', usuario: 'Usuário' };

    const nomeExibido = auth.name || auth.email;
    setKpi('usuario-nome', nomeExibido);
    setKpi('usuario-papel', PAPEL_LABEL[auth.role] || auth.role);
    setKpi('usuario-avatar', nomeExibido.charAt(0).toUpperCase());

    const bloco = document.getElementById('usuario-logado');
    if (bloco) bloco.hidden = false;

    const btnSair = document.getElementById('btn-sair');
    if (btnSair) btnSair.addEventListener('click', fazerLogout);

    // POST /sync/run exige admin ou gestor (ver app/routers/dashboard.py)
    // — usuário comum nem vê o botão, pra não clicar e tomar 403 à toa.
    const btnSincronizar = document.getElementById('btn-sincronizar');
    if (btnSincronizar && (auth.role === 'admin' || auth.role === 'gestor')) {
        btnSincronizar.hidden = false;
        btnSincronizar.addEventListener('click', sincronizarAgora);
    }

    const btnRelatorioGeral = document.getElementById('btn-relatorio-geral');
    if (btnRelatorioGeral) {
        btnRelatorioGeral.addEventListener('click', baixarRelatorioGeral);
    }
}

// Baixa um único Excel com todos os alunos de todas as escolas/turmas
// (respeitando o filtro de trilha/instituição selecionado no topo) —
// evita ter que abrir turma por turma pra baixar o relatório de cada uma.
async function baixarRelatorioGeral() {
    const btn = document.getElementById('btn-relatorio-geral');
    if (!btn || btn.disabled) return;

    const textoSpan = btn.querySelector('span');
    const textoOriginal = textoSpan.textContent;
    btn.disabled = true;
    textoSpan.textContent = 'Gerando...';

    try {
        const { trilha, instituicao } = lerFiltroSelecionado();
        const params = `instituicao=${encodeURIComponent(instituicao)}&trilha=${encodeURIComponent(trilha)}`;
        await baixarArquivoAutenticado(
            `${API_BASE}/turma/relatorio-geral/excel?${params}`,
            `relatorio-geral-${instituicao}.xlsx`
        );
    } finally {
        // finally, não só depois do await: se baixarArquivoAutenticado
        // lançar por algum motivo inesperado, o botão não pode ficar
        // travado em "Gerando..." pra sempre.
        btn.disabled = false;
        textoSpan.textContent = textoOriginal;
    }
}

// Busca os dados mais recentes da Ludos na hora — o endpoint só devolve
// a resposta quando a rodada inteira termina (ver POST /sync/run), o
// que pode levar vários minutos, então o botão fica desabilitado e
// girando até a resposta voltar, evitando clique duplo.
async function sincronizarAgora() {
    const btn = document.getElementById('btn-sincronizar');
    const texto = document.getElementById('btn-sincronizar-texto');
    if (!btn || btn.disabled) return;

    btn.disabled = true;
    btn.classList.add('girando');
    texto.textContent = 'Sincronizando...';

    try {
        const res = await fetchAutenticado(`${API_BASE}/sync/run`, { method: 'POST' });
        if (!res.ok) throw new Error(`Erro na API: ${res.status}`);
        const dados = await res.json();

        if (dados.status === 'sincronização executada') {
            const { trilha, instituicao } = lerFiltroSelecionado();
            await carregarDashboard(instituicao, trilha);
            alert('Sincronização concluída — dados atualizados.');
        } else {
            alert(dados.status || 'Já existe uma sincronização em andamento.');
        }
    } catch (err) {
        console.error('Falha ao sincronizar:', err);
        alert('Não foi possível sincronizar agora. Tente novamente em instantes.');
    } finally {
        btn.disabled = false;
        btn.classList.remove('girando');
        texto.textContent = 'Sincronizar';
    }
}

// Event Listeners
document.addEventListener('DOMContentLoaded', () => {
    if (!lerAuth()) return; // já foi redirecionado pro login lá em cima

    exibirUsuarioLogado();

    const selectUnico = document.getElementById('filtro-select');

    const { trilha: trilhaInicial, instituicao: instituicaoInicial } = lerFiltroSelecionado();
    carregarDashboard(instituicaoInicial, trilhaInicial);

    selectUnico.addEventListener('change', () => {
        const { trilha, instituicao } = lerFiltroSelecionado();
        carregarDashboard(instituicao, trilha);
        if (abaEnquetesAtiva()) carregarEnquetes(trilha);
    });

    const campoBuscaAlertas = document.getElementById('busca-alertas');
    if (campoBuscaAlertas) campoBuscaAlertas.addEventListener('input', filtrarAlertas);

    const campoBuscaTurmas = document.getElementById('busca-turmas');
    if (campoBuscaTurmas) campoBuscaTurmas.addEventListener('input', filtrarTurmas);

    document.querySelectorAll('.btn-grafico-pdf').forEach(btn => {
        btn.addEventListener('click', () => baixarGraficoPDF(btn.dataset.canvas, btn.dataset.titulo));
    });

    document.querySelectorAll('.aba-btn').forEach(btn => {
        btn.addEventListener('click', () => ativarAba(btn.dataset.pagina));
    });

    const usoPeriodo = document.getElementById('uso-periodo');
    usoPeriodo.addEventListener('change', () => {
        const custom = usoPeriodo.value === 'custom';
        document.getElementById('uso-datas').hidden = !custom;
        if (custom) {
            // Começa as datas no período que estava na tela, pra não abrir vazio.
            const atual = usoUltimoPeriodo || {};
            document.getElementById('uso-inicio').value = atual.inicio || '';
            document.getElementById('uso-fim').value = atual.fim || isoLocal(new Date());
        }
        carregarUsoPlataforma();
    });
    ['uso-inicio', 'uso-fim'].forEach(id => document.getElementById(id).addEventListener('change', carregarUsoPlataforma));
    document.getElementById('uso-agrupamento').addEventListener('change', carregarUsoPlataforma);

    document.querySelector('#tabela-turmas tbody').addEventListener('click', (e) => {
        const btn = e.target.closest('.btn-ver-alunos');
        if (btn) abrirModalTurma(btn.dataset.turma);
    });

    document.getElementById('modal-fechar').addEventListener('click', fecharModalTurma);
    document.getElementById('modal-turma').addEventListener('click', (e) => {
        if (e.target.id === 'modal-turma') fecharModalTurma();
    });
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') fecharModalTurma();
    });
});
