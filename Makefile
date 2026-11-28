# Makefile para executar o Gerador Inteligente de Questões no Windows.
# Requer GNU Make, Python Launcher (py) e os arquivos app.py/requirements.txt.

ifeq ($(OS),Windows_NT)
SHELL := cmd.exe
.SHELLFLAGS := /C
endif

PYTHON ?= py -3
VENV_PYTHON := .venv\Scripts\python.exe
REQUIREMENTS := requirements.txt
APP := app.py
TORCH_CPU_INDEX := https://download.pytorch.org/whl/cpu

.DEFAULT_GOAL := help
.PHONY: help setup install run dev check test info upgrade clean

help:
	@echo.
	@echo Gerador Inteligente de Questoes - comandos disponiveis:
	@echo   make setup    Cria o ambiente virtual e instala as dependencias
	@echo   make run      Prepara o ambiente e inicia o Streamlit
	@echo   make dev      Inicia o Streamlit em modo de desenvolvimento
	@echo   make check    Verifica dependencias e imports principais
	@echo   make test     Verifica a sintaxe dos arquivos Python
	@echo   make info     Mostra as versoes do Python e das bibliotecas
	@echo   make upgrade  Atualiza pip e aplica as versoes do requirements.txt
	@echo   make clean    Remove somente o ambiente virtual .venv
	@echo.

# Cria .venv somente se ainda nao existir. O Python do ambiente virtual
# precisa ser 3.11 a 3.14 (intersecao suportada pelas dependencias fixadas).
setup:
	@if not exist ".venv\Scripts\python.exe" $(PYTHON) -m venv .venv
	@"$(VENV_PYTHON)" -c "import sys; print('Python:', sys.version.split()[0]); assert (3, 11) <= sys.version_info[:2] < (3, 15), 'Use Python 3.11, 3.12, 3.13 ou 3.14. Recrie .venv com, por exemplo: make clean e make setup PYTHON=\"py -3.14\".'"
	@"$(VENV_PYTHON)" -m pip install --upgrade pip
	@"$(VENV_PYTHON)" -m pip install --extra-index-url $(TORCH_CPU_INDEX) torch==2.15.0
	@"$(VENV_PYTHON)" -m pip install -r $(REQUIREMENTS)

install: setup

# setup verifica/instala dependencias antes de iniciar o aplicativo.
run: setup
	@"$(VENV_PYTHON)" -m streamlit run $(APP)

dev: setup
	@"$(VENV_PYTHON)" -m streamlit run $(APP) --server.runOnSave true

check: setup
	@"$(VENV_PYTHON)" -m pip check
	@"$(VENV_PYTHON)" -c "import streamlit, torch, transformers, accelerate; print('Streamlit:', streamlit.__version__); print('PyTorch:', torch.__version__); print('Transformers:', transformers.__version__); print('Accelerate:', accelerate.__version__); print('CUDA disponivel:', torch.cuda.is_available())"

test: setup
	@"$(VENV_PYTHON)" -m compileall -q app.py gerador.py gerador_mock.py interface utils
	@echo Sintaxe Python verificada. Isso nao substitui testes funcionais do gerador.

info:
	@py --version
	@if exist ".venv\Scripts\python.exe" (".venv\Scripts\python.exe" -c "import sys; print('Python do ambiente:', sys.version)") else (echo Ambiente .venv ainda nao criado.)

upgrade: setup
	@"$(VENV_PYTHON)" -m pip install --upgrade pip
	@"$(VENV_PYTHON)" -m pip install --upgrade "streamlit>=1.40"
	@echo PyTorch, Transformers e Accelerate permanecem nas versoes fixadas em requirements.txt.

clean:
	@if exist ".venv" rmdir /s /q ".venv"
	@echo Ambiente virtual removido. Os arquivos do projeto e o cache do modelo foram preservados.
