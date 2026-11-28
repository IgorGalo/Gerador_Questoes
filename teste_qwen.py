import torch
from transformers import AutoTokenizer, AutoModelForCausalLM

modelo_id = "Qwen/Qwen2.5-1.5B-Instruct"
print("Carregando tokenizer...")
tokenizer = AutoTokenizer.from_pretrained(modelo_id)
print("Carregando modelo...")
modelo = AutoModelForCausalLM.from_pretrained(modelo_id,dtype=torch.float32,device_map="cpu")
print("Modelo carregado!")

mensagens = [{
        "role": "user",
        "content": "Com base em um dos conceitos de algebra linear,"
        "escolha um, explique o que é, qual o seu objetivo e dê um exemplo"
    }]
texto = tokenizer.apply_chat_template(mensagens,tokenize=False,add_generation_prompt=True)
entradas = tokenizer(texto, return_tensors="pt")
print("Gerando resposta...")
with torch.no_grad():
    saida = modelo.generate(**entradas,max_new_tokens=500,do_sample=False)
resposta = tokenizer.decode(
    saida[0][entradas["input_ids"].shape[1]:],
    skip_special_tokens=True
)
print("\nResposta do modelo:")
print(resposta)