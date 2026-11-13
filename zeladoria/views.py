"""
Camada de apresentação (View do MTV): recebe a requisição, chama a camada
de aplicação (servicos.py) e escolhe o template ou a resposta JSON.

As views não aplicam regras de negócio: visibilidade passa pela
PoliticaAcesso e toda mudança na OS passa pelo OrdemServicoService.
"""
import hashlib
import uuid
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.staticfiles import finders
from django.core.paginator import Paginator
from django.db import DatabaseError, connection, transaction
from django.db.models import Prefetch
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .autorizacao import login_requerido_json, perfil_requerido
from .dominio import DESCRICAO_STATUS, StatusOS
from .excecoes import RegraNegocioErro
from .forms import (
    AberturaOSForm,
    AtribuicaoForm,
    BuscaApartamentoForm,
    CadastroMoradorForm,
    CategorizacaoForm,
    ConsumoForm,
    FaltaMaterialForm,
    FiltroPainelForm,
    MudancaApartamentoForm,
    ObservacaoForm,
    OSTerceiroForm,
    PeriodoRelatorioForm,
    PriorizacaoForm,
    RecusaForm,
    RestricaoForm,
)
from .models import AlertaFaltaMaterial, Apartamento, Material, OrdemServico, Usuario
from .relatorios import RelatorioService
from .servicos import (
    ApartamentoService,
    ConsultasService,
    ExecucaoIdempotente,
    MaterialService,
    MoradiaService,
    OrdemServicoService,
    PoliticaAcesso,
)


# ---------------------------------------------------------------------------
# Utilitários das ações sobre a OS
# ---------------------------------------------------------------------------
def quer_json(request):
    """True quando a ação veio por fetch (fila offline do zelador, RNF03)."""
    return "application/json" in request.headers.get("Accept", "")


def _destino(request, os_):
    """Página para onde voltar depois da ação: ``proximo`` (se for deste site) ou a OS."""
    proximo = request.POST.get("proximo") or request.GET.get("proximo")
    if proximo and url_has_allowed_host_and_scheme(
        proximo, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return proximo
    return reverse("detalhe_os", args=[os_.protocolo])


def responder_acao(request, os_, mensagem=None, erro=None, status_http=400, extra=None):
    """
    Resposta comum às ações sobre uma OS.

    - Pelo navegador (formulário comum): mensagem na tela e redirecionamento
      de volta (padrão Post/Redirect/Get, evita reenvio ao recarregar).
    - Por fetch, pedindo JSON: ``{"ok", "mensagem"|"erro", "status", ...}``.
      A fila offline usa o código HTTP para decidir se tenta de novo.
    """
    if quer_json(request):
        dados = {
            "ok": erro is None,
            "protocolo": os_.protocolo,
            "status": os_.status,
            "status_nome": os_.get_status_display(),
        }
        dados["erro" if erro else "mensagem"] = erro or mensagem
        dados.update(extra or {})
        return JsonResponse(dados, status=status_http if erro else 200)
    if erro:
        messages.error(request, erro)
    else:
        messages.success(request, mensagem)
    return redirect(_destino(request, os_))


def primeiro_erro(form):
    """Primeira mensagem de erro do formulário, para exibir junto da ação."""
    for erros in form.errors.values():
        if erros:
            return erros[0]
    return "Confira os dados informados."


@login_required
def inicio(request):
    """Página inicial de cada perfil após o login."""
    if request.user.eh_morador:
        return redirect("minhas_os")
    if request.user.eh_coordenacao:
        return redirect("painel_coordenacao")
    if request.user.eh_zelador:
        return redirect("painel_zelador")
    return render(request, "zeladoria/inicio.html")


def cadastro(request):
    """Cadastro do morador (RF17). Ao concluir, o morador já entra logado."""
    if request.user.is_authenticated:
        return redirect("inicio")
    if request.method == "POST":
        form = CadastroMoradorForm(request.POST)
        if form.is_valid():
            usuario = form.save()
            login(request, usuario)
            messages.success(request, "Conta criada. Bem-vindo ao ZelaH8!")
            return redirect("inicio")
    else:
        form = CadastroMoradorForm()
    return render(request, "zeladoria/cadastro.html", {"form": form})


# ---------------------------------------------------------------------------
# Acompanhamento das OS (T07 — RF02, RNF05)
# ---------------------------------------------------------------------------
@perfil_requerido(Usuario.MORADOR)
def minhas_os(request):
    """Lista as OS abertas pelo morador, da mais recente para a mais antiga."""
    ordens = PoliticaAcesso.os_visiveis_para(request.user).order_by("-aberta_em")
    return render(request, "zeladoria/minhas_os.html", {"ordens": ordens})


def historico_da_os(os_, usuario):
    """
    Andamento da OS para a tela. O nome de quem fez cada mudança só aparece
    para a coordenação; morador e zelador veem o status e a data.
    """
    nomes_status = dict(OrdemServico.STATUS_CHOICES)
    mostrar_autor = usuario.eh_coordenacao
    return [
        {
            "status": nomes_status.get(h.status_novo, h.status_novo),
            "quando": h.alterado_em,
            "autor": h.alterado_por.nome if mostrar_autor else None,
        }
        for h in os_.historicos.select_related("alterado_por").order_by("alterado_em", "id")
    ]


def observacoes_da_os(os_):
    """Observações da OS em ordem de registro (RF10)."""
    return os_.observacoes.select_related("autor").order_by("criada_em", "id")


def contexto_materiais(os_, usuario):
    """Consumo registrado e formulário de material (RF15), para quem atende a OS."""
    contexto = {
        "consumos": os_.materiais_consumidos.select_related("material", "registrado_por").order_by("material__nome"),
    }
    contexto["alertas_abertos"] = (os_.alertas_falta.filter(resolvido_em__isnull=True)
                                   .select_related("material", "sinalizado_por").order_by("criado_em"))
    pode = PoliticaAcesso.pode_alterar(usuario, os_)
    if pode and os_.status in MaterialService.STATUS_COM_CONSUMO:
        contexto["form_consumo"] = ConsumoForm(auto_id="con_%s")
    if pode and os_.status in (StatusOS.EM_ANDAMENTO, StatusOS.AGUARDANDO_MATERIAL):
        contexto["form_falta"] = FaltaMaterialForm(auto_id="fal_%s")
    return contexto


@login_required
def detalhe_os(request, protocolo):
    """
    Situação e histórico de uma OS. A busca passa pela PoliticaAcesso:
    uma OS que o usuário não pode ver responde 404, como se não existisse.
    Para a coordenação, a mesma página traz as ações do atendimento (T12).
    """
    os_ = get_object_or_404(PoliticaAcesso.os_visiveis_para(request.user), protocolo=protocolo)
    if request.user.eh_zelador:
        # O zelador sempre vê a versão para celular, com a ação principal (T16).
        return _render_os_zelador(request, os_)
    contexto = {
        "os": os_,
        "historico": historico_da_os(os_, request.user),
        "descricao_status": DESCRICAO_STATUS.get(os_.status, ""),
        "observacoes": observacoes_da_os(os_),
        "form_observacao": ObservacaoForm(auto_id="obs_%s"),
    }
    if request.user.eh_coordenacao:
        contexto.update(contexto_materiais(os_, request.user))
        # RF14: quantas OS desta categoria a unidade teve na janela de reincidência.
        contexto["na_mesma_categoria"] = ConsultasService.na_mesma_categoria(os_)
        contexto["janela_reincidencia"] = ConsultasService.JANELA_REINCIDENCIA_DIAS
    if request.user.eh_coordenacao and not os_.finalizada:
        contexto["form_categorizacao"] = CategorizacaoForm(
            initial={"categoria": os_.categoria}, auto_id="cat_%s"
        )
        contexto["form_atribuicao"] = AtribuicaoForm(initial={"zelador": os_.zelador_id}, auto_id="atr_%s")
        contexto["form_prioridade"] = PriorizacaoForm(initial={"prioridade": os_.prioridade}, auto_id="pri_%s")
        contexto["form_recusa"] = RecusaForm(auto_id="rec_%s")
        contexto["form_categorizacao"].initial["prioridade"] = os_.prioridade
    return render(request, "zeladoria/detalhe_os.html", contexto)


# ---------------------------------------------------------------------------
# Ações da coordenação sobre a OS (T12 — RF04, RF05)
# ---------------------------------------------------------------------------
@perfil_requerido(Usuario.COORDENACAO)
@require_POST
def categorizar_os(request, protocolo):
    """Confirma ou corrige a categoria (RF05) e, se escolhido, já atribui (RF04)."""
    os_ = get_object_or_404(PoliticaAcesso.os_visiveis_para(request.user), protocolo=protocolo)
    form = CategorizacaoForm(request.POST)
    if not form.is_valid():
        return responder_acao(request, os_, erro=primeiro_erro(form))
    zelador = form.cleaned_data.get("zelador")
    try:
        # Categorizar e atribuir juntos: ou as duas mudanças valem, ou nenhuma.
        with transaction.atomic():
            OrdemServicoService.categorizar(os_, form.cleaned_data["categoria"], request.user)
            if form.cleaned_data.get("prioridade"):
                OrdemServicoService.priorizar(os_, form.cleaned_data["prioridade"], request.user)
            if zelador:
                OrdemServicoService.atribuir(os_, zelador, request.user)
    except RegraNegocioErro as erro:
        os_.refresh_from_db()
        return responder_acao(request, os_, erro=str(erro), status_http=erro.status_http)
    mensagem = f"OS {os_.protocolo} categorizada como {os_.get_categoria_display().lower()}."
    if zelador:
        mensagem += f" Atribuída a {zelador.nome}."
    return responder_acao(request, os_, mensagem)


@perfil_requerido(Usuario.COORDENACAO)
@require_POST
def atribuir_os(request, protocolo):
    """Atribui ou reatribui a OS a um zelador ativo (RF04)."""
    os_ = get_object_or_404(PoliticaAcesso.os_visiveis_para(request.user), protocolo=protocolo)
    form = AtribuicaoForm(request.POST)
    if not form.is_valid():
        return responder_acao(request, os_, erro=primeiro_erro(form))
    zelador = form.cleaned_data["zelador"]
    try:
        OrdemServicoService.atribuir(os_, zelador, request.user)
    except RegraNegocioErro as erro:
        return responder_acao(request, os_, erro=str(erro), status_http=erro.status_http)
    return responder_acao(request, os_, f"OS {os_.protocolo} atribuída a {zelador.nome}.")


@perfil_requerido(Usuario.COORDENACAO)
def nova_os_terceiro(request):
    """A coordenação registra uma OS relatada por terceiro, como a faxineira (RF12)."""
    form = OSTerceiroForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        dados = form.cleaned_data
        try:
            os_ = OrdemServicoService.abrir_os_terceiro(dados, dados["apartamento"], dados["nome_terceiro"], request.user)
        except RegraNegocioErro as erro:
            messages.error(request, str(erro))
        else:
            messages.success(request, f"OS {os_.protocolo} registrada para o apartamento {os_.apartamento}, relatada por {os_.nome_terceiro}.")
            return redirect("detalhe_os", protocolo=os_.protocolo)
    return render(request, "zeladoria/coordenacao/nova_os.html", {"form": form})


@perfil_requerido(Usuario.COORDENACAO)
@require_POST
def recusar_os(request, protocolo):
    """Recusa/encerra OS de serviço não atendido, com orientação ao morador (RF11)."""
    os_ = get_object_or_404(PoliticaAcesso.os_visiveis_para(request.user), protocolo=protocolo)
    form = RecusaForm(request.POST)
    if not form.is_valid():
        return responder_acao(request, os_, erro=primeiro_erro(form))
    try:
        OrdemServicoService.recusar(os_, form.cleaned_data["motivo"], form.cleaned_data["orientacao"], request.user)
    except RegraNegocioErro as erro:
        return responder_acao(request, os_, erro=str(erro), status_http=erro.status_http)
    return responder_acao(request, os_, f"OS {os_.protocolo} recusada. O morador verá o motivo e a orientação.")


@perfil_requerido(Usuario.COORDENACAO)
@require_POST
def priorizar_os(request, protocolo):
    """Define a prioridade conforme urgência e tipo (RF06)."""
    os_ = get_object_or_404(PoliticaAcesso.os_visiveis_para(request.user), protocolo=protocolo)
    form = PriorizacaoForm(request.POST)
    if not form.is_valid():
        return responder_acao(request, os_, erro=primeiro_erro(form))
    try:
        OrdemServicoService.priorizar(os_, form.cleaned_data["prioridade"], request.user)
    except RegraNegocioErro as erro:
        return responder_acao(request, os_, erro=str(erro), status_http=erro.status_http)
    return responder_acao(request, os_, f"Prioridade da OS {os_.protocolo}: {os_.get_prioridade_display().lower()}.")



# ---------------------------------------------------------------------------
# Abertura de OS (T06 — RF01)
# ---------------------------------------------------------------------------
@perfil_requerido(Usuario.MORADOR)
def abrir_os(request):
    if request.user.apartamento_id is None:
        messages.error(request, "Sua conta não está vinculada a um apartamento. Procure a coordenação.")
        return redirect("minhas_os")
    if request.method == "POST":
        form = AberturaOSForm(request.POST)
        if form.is_valid():
            os_ = OrdemServicoService.abrir_os(form.cleaned_data, request.user)
            messages.success(request, f"OS aberta. Guarde o protocolo {os_.protocolo} para acompanhar.")
            return redirect("detalhe_os", protocolo=os_.protocolo)
    else:
        form = AberturaOSForm()
    return render(request, "zeladoria/abrir_os.html", {"form": form})



# ---------------------------------------------------------------------------
# Troca de apartamento pelo morador
# ---------------------------------------------------------------------------
@perfil_requerido(Usuario.MORADOR)
def meu_apartamento(request):
    if request.method == "POST":
        form = MudancaApartamentoForm(request.user, request.POST)
        if form.is_valid():
            novo = form.cleaned_data["apartamento"]
            MoradiaService.trocar_apartamento(request.user, novo, autor=request.user)
            messages.success(
                request,
                f"Apartamento atualizado para {novo}. As OS que você já abriu continuam em Minhas OS.",
            )
            return redirect("minhas_os")
    else:
        form = MudancaApartamentoForm(request.user)
    mudancas = request.user.mudancas_apartamento.select_related("apartamento_anterior", "apartamento_novo")[:5]
    return render(request, "zeladoria/meu_apartamento.html", {"form": form, "mudancas": mudancas})



# ---------------------------------------------------------------------------
# Painel da coordenação (T11 — RF03)
# ---------------------------------------------------------------------------
OS_POR_PAGINA = 20


@perfil_requerido(Usuario.COORDENACAO)
def painel_coordenacao(request):
    """
    Todas as OS, da mais recente para a mais antiga, com busca e filtros por
    status, categoria, bloco/apartamento e zelador. A consulta passa pela
    PoliticaAcesso, como as demais telas (RNF05).
    """
    form = FiltroPainelForm(request.GET or None)
    visiveis = PoliticaAcesso.os_visiveis_para(request.user)
    filtradas = form.filtrar(visiveis) if form.is_bound else visiveis

    # Contagem por status com os demais filtros aplicados (o de status não),
    # para mostrar o tamanho de cada fila.
    sem_status = request.GET.copy()
    sem_status.pop("status", None)
    sem_status.pop("pagina", None)
    form_contagem = FiltroPainelForm(sem_status or None)
    base_contagem = form_contagem.filtrar(visiveis) if form_contagem.is_bound else visiveis
    nomes = dict(OrdemServico.STATUS_CHOICES)
    contagem = [
        {"codigo": c, "nome": nomes[c], "total": n}
        for c, n in base_contagem.contagem_por_status().items()
    ]

    # Ordem padrão: mais recentes primeiro (CT-P01). "Mais urgentes" usa o peso
    # da prioridade (RF06) e, na mesma prioridade, a mais antiga primeiro.
    ordenadas = filtradas.ordenadas_por_prioridade() if form.por_prioridade else filtradas.order_by("-aberta_em", "-id")
    pagina = Paginator(ordenadas, OS_POR_PAGINA).get_page(request.GET.get("pagina"))
    parametros = request.GET.copy()
    parametros.pop("pagina", None)
    return render(request, "zeladoria/painel_coordenacao.html", {
        "form": form,
        "pagina": pagina,
        "contagem": contagem,
        "total": pagina.paginator.count,
        "parametros": parametros.urlencode(),
        "sem_status": sem_status.urlencode(),
    })


# ---------------------------------------------------------------------------
# Tela do zelador no celular (T16 — RF08; T17 — RF09, RNF03)
# ---------------------------------------------------------------------------
DIAS_CONCLUIDAS_RECENTES = 7


@perfil_requerido(Usuario.ZELADOR)
def painel_zelador(request):
    """
    As OS atribuídas ao zelador autenticado (RF08), da mais urgente para a
    menos urgente. A consulta passa pela PoliticaAcesso: o filtro por
    zelador é feito no banco, não na interface (RNF05).
    """
    minhas = PoliticaAcesso.os_visiveis_para(request.user)
    # Cada cartão mostra o que falta (RF16), numa única consulta extra.
    faltas = Prefetch(
        "alertas_falta", to_attr="faltas_abertas",
        queryset=AlertaFaltaMaterial.objects.filter(resolvido_em__isnull=True).select_related("material"),
    )
    em_execucao = list(minhas.em_execucao().ordenadas_por_prioridade().prefetch_related(faltas))
    limite = timezone.now() - timedelta(days=DIAS_CONCLUIDAS_RECENTES)
    concluidas = minhas.filter(status=StatusOS.CONCLUIDO, concluida_em__gte=limite).order_by("-concluida_em")[:10]
    return render(request, "zeladoria/zelador/painel.html", {
        "em_execucao": em_execucao,
        "concluidas": concluidas,
        "dias_concluidas": DIAS_CONCLUIDAS_RECENTES,
    })


@perfil_requerido(Usuario.ZELADOR)
def detalhe_os_zelador(request, protocolo):
    """Detalhe da OS para o celular do zelador; OS de outro zelador responde 404 (CT-Z02)."""
    os_ = get_object_or_404(PoliticaAcesso.os_visiveis_para(request.user), protocolo=protocolo)
    return _render_os_zelador(request, os_)


def _render_os_zelador(request, os_):
    """Uma OS na tela do zelador: dados para a visita e uma ação principal por tela (RNF02)."""
    return render(request, "zeladoria/zelador/detalhe.html", {
        "os": os_,
        "historico": historico_da_os(os_, request.user),
        "observacoes": observacoes_da_os(os_),
        "form_observacao": ObservacaoForm(auto_id="obs_%s"),
        **contexto_materiais(os_, request.user),
        # Chave de idempotência do formulário (T17). A fila offline gera
        # outra a cada envio; sem JavaScript, cada carga da página tem a sua.
        "chave_envio": uuid.uuid4(),
    })


@login_requerido_json
@require_POST
def concluir_os(request, protocolo):
    """
    O "check" de conclusão (RF09): EM_ANDAMENTO -> CONCLUIDO, pelo zelador
    atribuído ou pela coordenação. Idempotente pela chave de envio (RNF03):
    o reenvio da fila offline não grava a conclusão duas vezes (CT-Z05).
    """
    os_ = get_object_or_404(PoliticaAcesso.os_visiveis_para(request.user), protocolo=protocolo)
    try:
        _, repetido = ExecucaoIdempotente.executar(
            request.POST.get("chave"), request.user, os_, "concluir",
            lambda: OrdemServicoService.concluir(os_, request.user),
        )
    except RegraNegocioErro as erro:
        os_.refresh_from_db()
        return responder_acao(request, os_, erro=str(erro), status_http=erro.status_http)
    os_.refresh_from_db()
    if repetido:
        mensagem = f"A conclusão da OS do apartamento {os_.apartamento} já estava registrada."
    else:
        mensagem = f"OS do apartamento {os_.apartamento} concluída. Bom trabalho!"
    return responder_acao(request, os_, mensagem, extra={"repetido": repetido})


@login_requerido_json
@require_POST
def adicionar_observacao(request, protocolo):
    """
    Observação na OS (RF10), por quem a enxerga. Idempotente pela chave de
    envio, para a fila offline do zelador (RNF03).
    """
    os_ = get_object_or_404(PoliticaAcesso.os_visiveis_para(request.user), protocolo=protocolo)
    form = ObservacaoForm(request.POST)
    if not form.is_valid():
        return responder_acao(request, os_, erro=primeiro_erro(form))
    try:
        _, repetido = ExecucaoIdempotente.executar(
            request.POST.get("chave"), request.user, os_, "observacao",
            lambda: OrdemServicoService.adicionar_observacao(os_, form.cleaned_data["texto"], request.user),
        )
    except RegraNegocioErro as erro:
        return responder_acao(request, os_, erro=str(erro), status_http=erro.status_http)
    mensagem = "Esta observação já estava registrada." if repetido else "Observação registrada."
    return responder_acao(request, os_, mensagem, extra={"repetido": repetido})


@login_requerido_json
@require_POST
def registrar_consumo(request, protocolo):
    """Material usado na OS (RF15), pelo zelador atribuído ou pela coordenação; idempotente (RNF03)."""
    os_ = get_object_or_404(PoliticaAcesso.os_visiveis_para(request.user), protocolo=protocolo)
    form = ConsumoForm(request.POST)
    if not form.is_valid():
        return responder_acao(request, os_, erro=primeiro_erro(form))
    material, quantidade = form.cleaned_data["material"], form.cleaned_data["quantidade"]
    try:
        _, repetido = ExecucaoIdempotente.executar(
            request.POST.get("chave"), request.user, os_, "consumo",
            lambda: MaterialService.registrar_consumo(os_, material, quantidade, request.user),
        )
    except RegraNegocioErro as erro:
        return responder_acao(request, os_, erro=str(erro), status_http=erro.status_http)
    quantidade_txt = f"{quantidade.normalize():f}".replace(".", ",")
    mensagem = ("Este registro de material já tinha sido recebido." if repetido
                else f"Registrado: {quantidade_txt} {material.unidade_medida} de {material.nome}.")
    return responder_acao(request, os_, mensagem, extra={"repetido": repetido})


@login_requerido_json
@require_POST
def sinalizar_falta(request, protocolo):
    """Aviso de material em falta (RF16): a OS passa a aguardar material; idempotente (RNF03)."""
    os_ = get_object_or_404(PoliticaAcesso.os_visiveis_para(request.user), protocolo=protocolo)
    form = FaltaMaterialForm(request.POST)
    if not form.is_valid():
        return responder_acao(request, os_, erro=primeiro_erro(form))
    material = form.cleaned_data["material"]
    try:
        _, repetido = ExecucaoIdempotente.executar(
            request.POST.get("chave"), request.user, os_, "falta_material",
            lambda: MaterialService.sinalizar_falta(os_, material, request.user, form.cleaned_data.get("observacao")),
        )
    except RegraNegocioErro as erro:
        return responder_acao(request, os_, erro=str(erro), status_http=erro.status_http)
    os_.refresh_from_db()
    mensagem = ("Este aviso de falta já tinha sido recebido." if repetido
                else f"Falta de {material.nome} avisada à coordenação. A OS aguarda o material.")
    return responder_acao(request, os_, mensagem, extra={"repetido": repetido})


@login_requerido_json
@require_POST
def retomar_os(request, protocolo):
    """Material disponível (Figura 3): a OS volta a em andamento; idempotente (RNF03)."""
    os_ = get_object_or_404(PoliticaAcesso.os_visiveis_para(request.user), protocolo=protocolo)
    try:
        _, repetido = ExecucaoIdempotente.executar(
            request.POST.get("chave"), request.user, os_, "retomar",
            lambda: MaterialService.retomar(os_, request.user),
        )
    except RegraNegocioErro as erro:
        os_.refresh_from_db()
        return responder_acao(request, os_, erro=str(erro), status_http=erro.status_http)
    os_.refresh_from_db()
    mensagem = ("A retomada já tinha sido registrada." if repetido
                else f"OS do apartamento {os_.apartamento} de volta ao atendimento.")
    return responder_acao(request, os_, mensagem, extra={"repetido": repetido})


@perfil_requerido(Usuario.COORDENACAO)
def materiais(request):
    """Avisos de falta abertos, por material, e o consumo recente (RF15, RF16)."""
    return render(request, "zeladoria/coordenacao/materiais.html", {
        "grupos": MaterialService.alertas_por_material(),
        "consumo": MaterialService.consumo_no_periodo(30),
        # Marcados como em falta (no Admin) sem nenhum aviso aberto de OS.
        "marcados_sem_aviso": Material.objects.filter(em_falta=True).exclude(
            pk__in=MaterialService.alertas_abertos().values("material_id")).order_by("nome"),
    })


@perfil_requerido(Usuario.COORDENACAO)
@require_POST
def material_reposto(request, material_id):
    """A coordenação comprou o material: resolve os avisos e retoma as OS que só esperavam por ele (RF16)."""
    material = get_object_or_404(Material, pk=material_id)
    try:
        retomadas = MaterialService.material_reposto(material, request.user)
    except RegraNegocioErro as erro:
        messages.error(request, str(erro))
    else:
        messages.success(request, f"{material.nome} reposto. {len(retomadas)} OS voltaram ao atendimento.")
    return redirect("materiais")


# ---------------------------------------------------------------------------
# Funcionamento sem rede da tela do zelador (T17 — RNF03)
# ---------------------------------------------------------------------------
# Arquivos guardados no celular pelo service worker. Se o conteúdo de algum
# mudar, a versão muda e o celular baixa a nova versão na próxima visita.
ARQUIVOS_OFFLINE = ("zeladoria/css/zelah8.css", "zeladoria/js/fila-offline.js", "zeladoria/img/icone.svg")


def versao_offline():
    """Resumo (hash) do conteúdo dos arquivos guardados pelo service worker."""
    resumo = hashlib.sha256()
    for nome in ARQUIVOS_OFFLINE:
        caminho = finders.find(nome)
        if caminho:
            with open(caminho, "rb") as arquivo:
                resumo.update(arquivo.read())
    return resumo.hexdigest()[:12]


def service_worker(request):
    """
    Service worker da tela do zelador, em /zelador/sw.js para que o escopo
    seja /zelador/ (só as páginas do zelador funcionam sem rede). É público:
    o navegador o busca para checar atualizações mesmo sem sessão.
    """
    resposta = render(
        request, "zeladoria/zelador/sw.js",
        {"versao": versao_offline(), "arquivos": ARQUIVOS_OFFLINE},
        content_type="application/javascript; charset=utf-8",
    )
    resposta["Cache-Control"] = "no-cache"
    return resposta


def manifesto(request):
    """Manifesto do aplicativo web: permite "Adicionar à tela inicial" no celular."""
    from django.templatetags.static import static

    dados = {
        "name": "ZelaH8 — Zeladoria do H8",
        "short_name": "ZelaH8",
        "description": "Ordens de serviço atribuídas ao zelador.",
        "start_url": reverse("painel_zelador"),
        "scope": reverse("painel_zelador"),
        "display": "standalone",
        "background_color": "#f3f5f7",
        "theme_color": "#1c2733",
        "lang": "pt-BR",
        "icons": [{"src": static("zeladoria/img/icone.svg"), "sizes": "any", "type": "image/svg+xml"}],
    }
    return JsonResponse(dados, content_type="application/manifest+json", json_dumps_params={"ensure_ascii": False})


def offline_zelador(request):
    """Página mostrada pelo service worker quando não há rede nem cópia guardada."""
    return render(request, "zeladoria/zelador/offline.html")


# ---------------------------------------------------------------------------
# Verificação de saúde para a hospedagem (T08 — RNF06)
# ---------------------------------------------------------------------------
def saude(request):
    """
    Responde se a aplicação e o banco estão de pé. Usada pelo Render
    (healthCheckPath no render.yaml), pelo job do Docker no GitHub Actions
    (CT-D01) e pelo comando verificar_implantacao (CT-D02). Pública e sem
    dados: não revela nada além de "ok" ou "erro".
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return JsonResponse({"status": "erro", "banco": "indisponível"}, status=503)
    return JsonResponse({"status": "ok", "banco": "ok"})


# ---------------------------------------------------------------------------
# Apartamentos: histórico de OS (RF14) e restrição financeira (RF13)
# ---------------------------------------------------------------------------
@perfil_requerido(Usuario.COORDENACAO)
def apartamentos(request):
    """Busca de unidade e lista das que mais tiveram OS na janela de reincidência (RF14)."""
    form = BuscaApartamentoForm(request.GET or None)
    if form.is_bound and form.is_valid():
        ap = form.cleaned_data["apartamento"]
        return redirect("historico_apartamento", bloco=ap.bloco, numero=ap.numero)
    return render(request, "zeladoria/coordenacao/apartamentos.html", {
        "form": form,
        "mais_os": ConsultasService.apartamentos_com_mais_os(),
        "com_restricao": Apartamento.objects.filter(restricao_financeira=True).order_by("bloco", "numero"),
        "janela": ConsultasService.JANELA_REINCIDENCIA_DIAS,
    })


@perfil_requerido(Usuario.COORDENACAO)
def historico_apartamento(request, bloco, numero):
    """Histórico de OS da unidade, com o resumo por categoria e a reincidência (RF14)."""
    ap = get_object_or_404(Apartamento, bloco=bloco.upper(), numero=str(int(numero)))
    return render(request, "zeladoria/coordenacao/apartamento.html", {
        "ap": ap,
        "ordens": ConsultasService.historico_apartamento(ap),
        "resumo": ConsultasService.resumo_por_categoria(ap),
        "moradores": ap.usuario_set.filter(perfil=Usuario.MORADOR, ativo=True).order_by("nome"),
        "form_restricao": RestricaoForm(initial={"restricao_financeira": ap.restricao_financeira}),
        "janela": ConsultasService.JANELA_REINCIDENCIA_DIAS,
        "limiar": ConsultasService.LIMIAR_REINCIDENCIA,
    })


@perfil_requerido(Usuario.COORDENACAO)
@require_POST
def definir_restricao(request, bloco, numero):
    """Marca ou retira a restrição financeira da unidade (RF13)."""
    ap = get_object_or_404(Apartamento, bloco=bloco.upper(), numero=str(int(numero)))
    form = RestricaoForm(request.POST)
    form.is_valid()  # campo booleano opcional: sempre válido
    com_restricao = form.cleaned_data.get("restricao_financeira", False)
    try:
        mudou = ApartamentoService.definir_restricao(ap, com_restricao, request.user)
    except RegraNegocioErro as erro:
        messages.error(request, str(erro))
    else:
        if mudou:
            estado = "marcada" if com_restricao else "retirada"
            messages.success(request, f"Restrição financeira {estado} para o apartamento {ap}.")
        else:
            messages.info(request, "Nada mudou na restrição financeira.")
    return redirect("historico_apartamento", bloco=ap.bloco, numero=ap.numero)


# ---------------------------------------------------------------------------
# Relatórios (RF18 — incremento 3)
# ---------------------------------------------------------------------------
@perfil_requerido(Usuario.COORDENACAO)
def relatorios(request):
    """
    Indicadores das OS abertas no período (RF18) e exportação em CSV
    (?formato=csv) para a planilha da coordenação.
    """
    inicio_padrao, fim_padrao = PeriodoRelatorioForm.periodo_padrao()
    dados = request.GET if {"inicio", "fim"} <= set(request.GET) else None
    form = PeriodoRelatorioForm(dados, initial={"inicio": inicio_padrao, "fim": fim_padrao})
    inicio, fim = form.periodo()
    if request.GET.get("formato") == "csv":
        resposta = HttpResponse(content_type="text/csv; charset=utf-8")
        resposta["Content-Disposition"] = f'attachment; filename="zelah8_os_{inicio:%Y%m%d}_{fim:%Y%m%d}.csv"'
        RelatorioService.escrever_csv(resposta, inicio, fim)
        return resposta
    contexto = RelatorioService.gerar(inicio, fim)
    contexto["form"] = form
    contexto["consulta_csv"] = f"inicio={inicio:%Y-%m-%d}&fim={fim:%Y-%m-%d}&formato=csv"
    return render(request, "zeladoria/coordenacao/relatorios.html", contexto)


# ---------------------------------------------------------------------------
# Páginas de orientação (T24 — RNF02)
# ---------------------------------------------------------------------------
def _status_explicados():
    return [{"codigo": s.value, "nome": s.label, "descricao": DESCRICAO_STATUS[s]} for s in StatusOS]


def ajuda(request):
    """Índice das páginas de orientação. Público: o morador pode ler antes de criar a conta."""
    return render(request, "zeladoria/ajuda/indice.html")


def ajuda_morador(request):
    """Como abrir e acompanhar uma OS (T24)."""
    return render(request, "zeladoria/ajuda/morador.html", {"status": _status_explicados()})


def ajuda_equipe(request):
    """Como zeladores e coordenação usam o sistema (T24)."""
    return render(request, "zeladoria/ajuda/equipe.html", {"status": _status_explicados()})
