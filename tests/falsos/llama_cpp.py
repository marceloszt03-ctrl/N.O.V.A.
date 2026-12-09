class Llama:
    respuestas = ["¡Buenas noches! Estoy muy bien, gracias por preguntar. ¿En qué le sirvo?\n\nInstrucción 2: blah"]
    def __init__(self, **kw): self.kw = kw
    def __call__(self, prompt, **kw):
        texto = Llama.respuestas[0] if "Extrae datos" not in prompt else '["El usuario se llama Marcelo"]'
        for i in range(0, len(texto), 5):
            yield {"choices": [{"text": texto[i:i+5]}]}
