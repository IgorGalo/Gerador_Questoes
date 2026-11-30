# Makefile para executar o Gerador Inteligente de Questoes no Windows.
# Requer GNU Make, Python Launcher (py), Ollama e os arquivos app.py/requirements.txt.

ifeq ($(OS),Windows_NT)
SHELL := cmd.exe
.SHELLFLAGS := /C
endif

PYTHON ?= py -3
VENV_PYTHON := .venv\Scripts\python.exe
REQUIREMENTS := requirements.txt
APP := app.py
OLLAMA_URL := http://localhost:11434
OLLAMA_MODEL := hf.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF:Q4_K_M

.DEFAULT_GOAL := help
.PHONY: help setup install run dev check test info upgrade clean ollama-install ollama-upgrade ollama-status model

help:
	@echo.
	@echo Gerador Inteligente de Questoes - comandos disponiveis:
	@echo   make ollama-install  Instala o Ollama via winget (so na primeira vez)
	@echo   make setup           Cria o ambiente virtual e instala as dependencias
	@echo   make model           Baixa o modelo no Ollama (opcional, ~1 GB)
	@echo   make run             Prepara o ambiente, verifica o Ollama e inicia o Streamlit
	@echo   make dev             Inicia o Streamlit em modo de desenvolvimento
	@echo   make check           Verifica dependencias, Ollama e modelo
	@echo   make test            Verifica a sintaxe dos arquivos Python
	@echo   make info            Mostra as versoes do Python e do Ollama
	@echo   make upgrade         Atualiza pip, Streamlit e Ollama (instala se faltar) e baixa o modelo
	@echo   make clean           Remove somente o ambiente virtual .venv
	@echo.

# Cria .venv somente se ainda nao existir. O Python do ambiente virtual
# precisa ser 3.11 a 3.14 (faixa suportada pelas dependencias fixadas).
setup:
	@if not exist ".venv\Scripts\python.exe" $(PYTHON) -m venv .venv
	@"$(VENV_PYTHON)" -c "import sys; print('Python:', sys.version.split()[0]); assert (3, 11) <= sys.version_info[:2] < (3, 15), 'Use Python 3.11, 3.12, 3.13 ou 3.14. Recrie .venv com, por exemplo: make clean e make setup PYTHON=\"py -3.14\".'"
	@"$(VENV_PYTHON)" -m pip install --upgrade pip
	@"$(VENV_PYTHON)" -m pip install -r $(REQUIREMENTS)

install: setup

# Instala o Ollama pelo winget, se ainda nao estiver no PATH.
# Depois da instalacao, feche e abra o terminal para o PATH ser atualizado.
ollama-install:
	@where ollama >nul 2>&1 && (echo Ollama ja esta instalado.) || (winget install -e --id Ollama.Ollama && echo. && echo Ollama instalado. Feche e abra o terminal e rode make run.)

# Verifica se o servidor do Ollama esta respondendo.
ollama-status: setup
	@"$(VENV_PYTHON)" -c "import urllib.request as u; u.urlopen('$(OLLAMA_URL)/api/tags', timeout=5)" >nul 2>&1 || (echo Ollama nao esta em execucao. Instale com make ollama-install ou abra o aplicativo Ollama. & exit /b 1)
	@echo Ollama em execucao.

# Baixa o modelo antecipadamente. Se nao rodar, o gerador.py baixa sozinho
# na primeira geracao.
model: ollama-status
	@ollama pull $(OLLAMA_MODEL)

# setup verifica/instala dependencias e ollama-status confere o Ollama
# antes de iniciar o aplicativo.
run: setup ollama-status
	@"$(VENV_PYTHON)" -m streamlit run $(APP)

dev: setup ollama-status
	@"$(VENV_PYTHON)" -m streamlit run $(APP) --server.runOnSave true

check: setup ollama-status
	@"$(VENV_PYTHON)" -m pip check
	@"$(VENV_PYTHON)" -c "import streamlit; print('Streamlit:', streamlit.__version__)"
	@"$(VENV_PYTHON)" -c "import json, urllib.request as u; m = [x['name'] for x in json.load(u.urlopen('$(OLLAMA_URL)/api/tags', timeout=5))['models']]; print('Modelos no Ollama:', m); print('Modelo do projeto instalado:', any(n.startswith('$(OLLAMA_MODEL)') for n in m))"

test: setup
	@"$(VENV_PYTHON)" -m compileall -q app.py gerador.py gerador_mock.py interface utils
	@echo Sintaxe Python verificada. Isso nao substitui testes funcionais do gerador.

info:
	@py --version
	@if exist ".venv\Scripts\python.exe" (".venv\Scripts\python.exe" -c "import sys; print('Python do ambiente:', sys.version)") else (echo Ambiente .venv ainda nao criado.)
	@where ollama >nul 2>&1 && (ollama --version) || (echo Ollama nao encontrado no PATH.)

# Instala o Ollama se faltar, ou o atualiza se ja existir.
# O '& echo.' impede que 'sem atualizacao disponivel' seja tratado como erro.
ollama-upgrade:
	@where ollama >nul 2>&1 && (winget upgrade -e --id Ollama.Ollama --accept-source-agreements --accept-package-agreements & echo.) || (winget install -e --id Ollama.Ollama --accept-source-agreements --accept-package-agreements && echo Ollama instalado. Se o proximo passo falhar, feche e abra o terminal e rode make model.)

# Um unico comando: dependencias Python + Ollama + modelo.
upgrade: setup ollama-upgrade
	@"$(VENV_PYTHON)" -m pip install --upgrade pip
	@"$(VENV_PYTHON)" -m pip install --upgrade "streamlit>=1.40"
	@where ollama >nul 2>&1 && (ollama pull $(OLLAMA_MODEL)) || (echo Nao foi possivel baixar o modelo agora. Abra o aplicativo Ollama e rode make model.)

clean:
	@if exist ".venv" rmdir /s /q ".venv"
	@echo Ambiente virtual removido. Os arquivos do projeto e os modelos do Ollama foram preservados.