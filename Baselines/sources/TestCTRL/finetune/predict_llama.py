# Copyright (c) Meta Platforms, Inc. and affiliates.
# This software may be used and distributed according to the terms of the Llama 2 Community License Agreement.

# from accelerate import init_empty_weights, load_checkpoint_and_dispatch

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
        load_in_8bit=quantization,
        device_map="auto",
        low_cpu_mem_usage=True,
    )
    return model

## Function to load the PeftModel for performance optimization
#def load_peft_model(model, peft_model):
#    peft_model = PeftModel.from_pretrained(model, peft_model)
#    return peft_model

# Loading the model from config to load FSDP checkpoints into that
def load_llama_from_config(config_path):
    model_config = LlamaConfig.from_pretrained(config_path) 
    model = LlamaForCausalLM(config=model_config)
    return model


def complete_java_statement(statement):
    stack = []
    mapping = {')': '(', '}': '{'}
    completion = {'(': ')', '{': '}', '"': '"'}

    in_quotes = False  # Track if we are inside double quotes

    for char in statement:
        if char == '"':
            if in_quotes:
                # If we are in quotes and encounter another quote, we consider the quotes to be closed
                in_quotes = False
                if stack and stack[-1] == '"':
                    stack.pop()
            else:
                # If we are not in quotes and encounter a quote, we consider the quotes to be opened
                in_quotes = True
                stack.append(char)
        elif char in "({" and not in_quotes:
            stack.append(char)
        elif char in ")}" and not in_quotes:
            # Check if the top of the stack has a matching opening character
            if stack and stack[-1] == mapping.get(char):
                stack.pop()
            else:
                # For unmatched closing characters, push its corresponding opening character to stack
                stack.append(mapping.get(char))

    # Complete the statement based on the stack content
    while stack:
        statement += completion[stack.pop()]

    # Add semicolon after the last closing parenthesis if not present
    if ")" in statement and not statement[statement.rfind(")") + 1:].strip():
        statement = statement[:statement.rfind(")") + 1] + ";" + statement[statement.rfind(")") + 1:]

    return statement


def remove_duplicate_statements(java_function):
    # Split the function into header and body
    header, body = java_function.split('{', 1)
    body = body.rsplit('}', 1)[0].strip()  # Remove the last '}' and strip any whitespace

    # Split the body into individual statements using ';' as delimiter
    statements = [stmt.strip() for stmt in body.split(';') if stmt.strip()]

    unique_statements = []
    seen_statements = set()

    for statement in statements:
        if statement not in seen_statements:
            seen_statements.add(statement)
            unique_statements.append(statement)

    # Reassemble the function using unique statements
    body = ';\n'.join(unique_statements) + ';'

    return header + "{\n" + body + "\n}"


def main(
    model_name,
    peft_model: str=None,
    output: str=None,
    quantization: bool=False,
    max_new_tokens =512, #The maximum numbers of tokens to generate
    data_file: str=None,
    seed: int=42, #seed value for reproducibility
    do_sample: bool=False, #Whether or not to use sampling ; use greedy decoding otherwise.
    min_length: int=128, #The minimum length of the sequence to be generated, input prompt + min_new_tokens
    use_cache: bool=True,  #[optional] Whether or not the model should use the past last key/values attentions Whether or not the model should use the past last key/values attentions (if applicable to the model) to speed up decoding.
    top_p: float=1.0, # [optional] If set to float < 1, only the smallest set of most probable tokens with probabilities that add up to top_p or higher are kept for generation.
    temperature: float=1.0, # [optional] The value used to modulate the next token probabilities.
    top_k: int=50, # [optional] The number of highest probability vocabulary tokens to keep for top-k-filtering.
    repetition_penalty: float=1.0, #The parameter for repetition penalty. 1.0 means no penalty.
    length_penalty: int=1, #[optional] Exponential penalty to the length that is used with beam-based generation. 
    max_padding_length: int=None, # the max padding length to be used with tokenizer padding the prompts.
    use_fast_kernels: bool = False, # Enable using SDPA from PyTroch Accelerated Transformers, make use Flash Attention and Xformer memory-efficient kernels
):

    # Set the seeds for reproducibility
    torch.cuda.manual_seed(seed)
    torch.manual_seed(seed)
    
    model = load_model(model_name, quantization)
    if peft_model:
        model = load_peft_model(model, peft_model)

    model.eval()
    
    if use_fast_kernels:
        """
        Setting 'use_fast_kernels' will enable
        using of Flash Attention or Xformer memory-efficient kernels 
        based on the hardware being used. This would speed up inference when used for batched inputs.
        """
        try:
            from optimum.bettertransformer import BetterTransformer
            model = BetterTransformer.transform(model)    
        except ImportError:
            print("Module 'optimum' not found. Please install 'optimum' it before proceeding.")

    tokenizer = LlamaTokenizer.from_pretrained(model_name)
    tokenizer.add_special_tokens(
        {
            "pad_token": "<PAD>",
        }
    )
    model.resize_token_embeddings(model.config.vocab_size + 1) 

    # read the data
    df = pd.read_csv(data_file)
    if 'Unnamed: 0' in df.columns:
        df = df.drop(['Unnamed: 0'], axis=1)
    data = df.to_dict("records")
    start = time.perf_counter()
    output_data = []
    for item in data:
        fm = item['src_fm']
        src_fm = 'Focal method: ' + fm + '\n\n Test case: '
        #fm_fc_ms_ff = item['src_fm_fc_ms_ff']
        #src_fm_fc_ms_ff = 'Focal method: ' + fm_fc_ms_ff + '\n\n Test case: '
        project_id = item['project_id']
        bug_id = item['bug_id']
        target = item['target']

        batch = tokenizer(src_fm, padding='max_length', truncation=True, max_length=max_padding_length, return_tensors="pt")
        batch = {k: v.to("cuda") for k, v in batch.items()}
        generation = ''
        generation_type = ''
        for i in range(5):
            with torch.no_grad():
                outputs = model.generate(**batch, max_new_tokens=2048, do_sample=True, temperature=0.5)
            generation = tokenizer.decode(outputs[0], skip_special_tokens=True)
            if '@Test' in generation:
                generation_type='Assisted Decoding'
                break
                #generation = generation.split("@Test")[-1]
                #generation = '@Test' + generation
                #break

            with torch.no_grad():
                outputs = model.generate(**batch, max_new_tokens=2048, penalty_alpha=0.6, top_k=4)
            generation = tokenizer.decode(outputs[0], skip_special_tokens=True)
            if '@Test' in generation:
                generation_type='Contrastive search'
                break

            with torch.no_grad():
                outputs = model.generate(**batch, max_new_tokens=2048, num_beams=5)
            generation = tokenizer.decode(outputs[0], skip_special_tokens=True)
            if '@Test' in generation:
                generation_type='Beam search'
                break

            #src_fm_gen_complete = complete_java_statement(generation)
            #src_gen = remove_duplicate_statements(src_fm_gen_complete)
        #if len(generation) == 0:
        #    continue
        print("Output:\n" + 100 *'-')
        print(generation)
        print("" + 100 *'-')
        output_data.append([project_id, bug_id, fm, generation, target, generation_type])

    output_dir = output
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    model_tmp = args.model_name.split("/")[-1]
    output_file = "tb_fm_predict_d4j_codellama_"+model_tmp+".csv"

    output_df = pd.DataFrame(output_data, columns=['project_id', 'bug_id', 'src_fm', 'target_src_gen', 'target', 'generation_type'])
    output_df.to_csv(os.path.join(output_dir, output_file), index=False)
    e2e_inference_time = (time.perf_counter()-start)*1000
    print(f"the inference time is {e2e_inference_time} ms")
    

# python predict_llama.py --data_file="/home/junweizhang/starcoder-main/dataset/focal_methods_d4j_5projects.csv" --model_name="/home/junweizhang/starcoder-main/checkpoints_testcase/codellama_rule_nlp_50k" --output="all_fm_predict_d4j_codellama_rule_nlp_50k.csv"
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data_file", type=str, help='csv file containing the focal method and test case in defects4j projects.')
    parser.add_argument("--output", type=str, help="the output path.")
    parser.add_argument("--model_name", type=str, help='model and tokenizer path fine-tuning by the cot.')

    args = parser.parse_args()

    main(model_name=args.model_name, data_file=args.data_file, output=args.output)

