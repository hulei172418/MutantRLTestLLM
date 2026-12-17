import os
import sys
import time
import argparse
import torch
from transformers import LlamaTokenizer
#from peft import PeftModel
from transformers import LlamaForCausalLM, LlamaConfig
import pandas as pd
import json

# Function to load the main model for text generation
def load_model(model_name, quantization):
    model = LlamaForCausalLM.from_pretrained(
        model_name,
        return_dict=True,
        load_in_8bit=False,
        device_map="auto",
        low_cpu_mem_usage=True,
    )
    return model

model_name = "/home/junweizhang/starcoder-main/checkpoints_testcase/cot_codellama_7b_instruct_combine_50k"
data_file = "/home/junweizhang/starcoder-main/dataset/trigger_bug_focal_methods_d4j_5projects.csv"
model = load_model(model_name, False)
tokenizer = LlamaTokenizer.from_pretrained(model_name)
tokenizer.add_special_tokens({"pad_token": "<PAD>",})
model.resize_token_embeddings(model.config.vocab_size + 1)
model.eval()

df = pd.read_csv(data_file)
if 'Unnamed: 0' in df.columns:
    df = df.drop(['Unnamed: 0'], axis=1)
data = df.to_dict("records")
start = time.perf_counter()
output_data = []
#datas = data[:10]
#for item in datas:
item = data[0]
fm = item['src_fm']
src_fm = 'Focal method: ' + fm + '\n\n Test case: '
fm_fc_ms_ff = item['src_fm_fc_ms_ff']
src_fm_fc_ms_ff = 'Focal method: ' + fm_fc_ms_ff + '\n\n Test case: '
project_id = item['project_id']
bug_id = item['bug_id']

batch = tokenizer(src_fm, padding='max_length', truncation=True, max_length=1024, return_tensors="pt")
batch = {k: v.to("cuda") for k, v in batch.items()}

with torch.no_grad():
    outputs = model.generate(
        **batch,
        #pad_token_id=tokenizer.eos_token_id,
        max_new_tokens=512,
        #num_return_sequences=5,
        num_beams=5,
        #top_p=0.95, top_k=0, do_sample=True,
        #penalty_alpha=0.6, top_k=4,
        #num_beams=5, do_sample=True,
        #do_sample=True, temperature=0.5,
        #do_sample=True,
        #temperature=0.5, do_sample=True,
        #min_length=min_length,
        #use_cache=use_cache,
        #top_k=top_k,
        #repetition_penalty=repetition_penalty,
        #length_penalty=length_penalty,
    )
generation = tokenizer.batch_decode(outputs, skip_special_tokens=True)[0]
print("Output:\n" + 100 *'-')
#for i, beam_output in enumerate(outputs):
#  print("{}: {}".format(i, tokenizer.decode(beam_output, skip_special_tokens=True)))
print(generation)
print("" + 100 *'-')
