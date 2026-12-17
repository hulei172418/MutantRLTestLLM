from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModelForCausalLM
from argparse import ArgumentParser
import torch
import time
import json
import os
import pandas as pd


def generate(tokenizer, prompt, model, config):
    input_ids = tokenizer(prompt, return_tensors="pt").input_ids.to(model.device)
    outputs = model.generate(input_ids=input_ids, max_new_tokens=args.max_new_tokens, temperature=args.temperature)
    decoded = tokenizer.decode(outputs[0], skip_special_tokens=True).strip()

    return decoded

def setup_model(args):
    model = AutoModelForCausalLM.from_pretrained(args.model_name, device_map="auto", torch_dtype=torch.float16)
    tokenizer = AutoTokenizer.from_pretrained(args.model_name)
    added_tokens = tokenizer.add_special_tokens({"bos_token": "<s>", "eos_token": "</s>", "pad_token": "<pad>"})

    if added_tokens > 0:
        model.resize_token_embeddings(len(tokenizer))

    print(f"Mem needed: {model.get_memory_footprint() / 1024 / 1024 / 1024:.2f} GB")
        
    return model, tokenizer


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


# python predict.py --model_name="/home/junweizhang/starcoder-main/checkpoints_testcase/final_checkpoint_cot_10k_starcoderplus-merged" --data_file="/home/junweizhang/starcoder-main/dataset" --max_new_tokens=512 --temperature=0.9
if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--data_file", type=str, help='csv file containing the focal method and test case in defects4j projects.')
    parser.add_argument("--output", type=str, help="the output path.")
    parser.add_argument("--model_name", type=str, help='model and tokenizer path fine-tuning by the cot.')
    parser.add_argument("--max_new_tokens", type=int, help='the max number of token generating by the model.')
    parser.add_argument("--temperature", type=float, help='temperature.')

    args = parser.parse_args()

    print("Setting up model")
    model, tokenizer = setup_model(args)

    print("Generating")
    start = time.time()

    df = pd.read_csv(args.data_file)
    if 'Unnamed: 0' in df.columns:
        df = df.drop(['Unnamed: 0'], axis=1)
    data = df.to_dict("records")
    # ['idx', 'project_id', 'bug_id', 'focal_method_class_name', 'test_case_class_name', 'target', 'src_fm', 'src_fm_fc_ms_ff']
    output_data = []
    for item in data:
        src_fm = item['src_fm']
        src_fm = 'Focal method: ' + src_fm + '\n\n Test case: '
        src_fm_fc_ms_ff = item['src_fm_fc_ms_ff'] + src_fm
        src_fm_fc_ms_ff = 'Focal method: ' + src_fm_fc_ms_ff + '\n\n Test case: '
        project_id = item['project_id']
        bug_id = item['bug_id']
        generation = generate(tokenizer, src_fm, model, args)
        src_fm_fc_ms_ff_generation = generate(tokenizer, src_fm_fc_ms_ff, model, args)
        src_fm_gen_complete = complete_java_statement(generation)
        src_fm_fc_gen_complete = complete_java_statement(src_fm_fc_ms_ff_generation)
        target_src_gen = remove_duplicate_statements(src_fm_gen_complete)
        target_src_fm_fc_gen = remove_duplicate_statements(src_fm_fc_gen_complete)
        output_data.append([project_id, bug_id, src_fm, src_fm_fc_ms_ff, target_src_gen, target_src_fm_fc_gen])
    
    # ############## adopt one focal method to test this function
    #test_prompt = 'Focal method: public static int toInt(final String str) {\n        return toInt(str, 0);\n    } \n\n Test case:'
    #generation = generate(tokenizer, test_prompt, model, args)
    #print(generation)
    # #############
    
    output_df = pd.DataFrame(output_data, columns=['project_id', 'bug_id', 'src_fm', 'src_fm_fc_ms_ff',  'target_src_gen', 'target_src_fm_fc_gen'])
    output_dir = args.output
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    model_tmp = args.model_name.split("/")[-1]
    output_file = 'all_focal_method_predict_d4j_'+model_tmp+'.csv'
    output_df.to_csv(os.path.join(output_dir, output_file))
    
    print(f"Done in {time.time() - start:.2f}s")
    print("finish...")


