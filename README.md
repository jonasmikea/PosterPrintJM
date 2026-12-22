# PosterPrintJM

Programa desktop leve e offline para Windows que redimensiona qualquer imagem e a divide em um **PDF multipáginas** pronto para imprimir em impressora comum, recortar e montar como pôster.

## Recursos

- **Dois modos de tamanho**:
  - **Por Medidas (`cm` ou `m`)**: ex.: `1,00 × 1,80 m` ou `100 × 180 cm`.
  - **Por Folhas**: ex.: `4 × 5 folhas`.
- **Papéis e orientação**: `A4`, `A3`, `Carta` e `Ofício` em **Vertical (Retrato)** ou **Horizontal (Paisagem)**.
- **Controle de proporção**: *Manter proporção* (padrão), *Recortar / Preencher* (sem distorcer) ou *Esticar*.
- **Acabamento profissional para montagem**:
  - **Margem da impressora** e **aba de sobreposição (overlap)** configuráveis em milímetros para colar sem frestas brancas.
  - **Marcas de corte** nos cantos e guias de alinhamento da aba de sobreposição nas margens.
  - **Numeração das folhas** (`L1 · C2`) e **Mapa de Montagem** opcional na 1ª página do PDF.
  - Opção para **ignorar páginas totalmente em branco**.
- **Preview em tempo real** com a grade de corte, cotas em centímetros e **alerta de qualidade (DPI)**.
- **Atualização automática integrada**: verifica novas versões via GitHub Releases (`update.json` + validação SHA-256), baixa e substitui o `PosterPrintJM.exe` automaticamente.

## Página Oficial e Download (Windows)

- **Landing Page oficial**: https://jonasmikea.github.io/PosterPrintJM/
- **Instalador Windows (Recomendado)**: [PosterPrintJM-Setup.exe](https://github.com/jonasmikea/PosterPrintJM/releases/latest/download/PosterPrintJM-Setup.exe)
- **Versão Portátil (sem instalar)**: [PosterPrintJM.exe](https://github.com/jonasmikea/PosterPrintJM/releases/latest/download/PosterPrintJM.exe)

## Como executar em modo desenvolvimento

- **Duplo clique** em `RODAR.bat` (abre diretamente a janela, sem terminal).
- Ou pelo terminal:
  ```powershell
  .\.venv\Scripts\python.exe main.py
  ```

## Como gerar o executável `.exe` localmente

Dê duplo clique em `GERAR-EXE.bat`. O executável standalone será criado em `dist\PosterPrintJM.exe`.

## Dica importante na hora de imprimir

Ao abrir o PDF gerado no navegador ou Adobe Reader, selecione **"Tamanho Real"** ou **"Escala 100%"** (desative *"Ajustar à página"*) para que o pôster saia exatamente com as medidas escolhidas.
