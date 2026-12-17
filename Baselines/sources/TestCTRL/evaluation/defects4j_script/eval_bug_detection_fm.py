import subprocess
import os
import glob
from pathlib import Path
from subprocess import run
import tarfile
import json
import pandas as pd
import numpy as np
import shutil
import logging

# the dir of evosuite projects including {project_id}-{bug_id}b-{test_generator}.{bug_id}.tar.bz2 of all d4j projects 
all_projects_dir = "/data1/junweizhang/d4j_tests_buggy"
fixed_project_dir = "/data1/junweizhang/defect_test"
# the dir of new Archive
aggregate_dir = "/data1/junweizhang/test_generation/aggretated_d4j_tests"
fixed_aggregate_dir = "/data1/junweizhang/test_generation/fixed_aggretated_d4j_tests"
generator='evosuite'

"""
1. 解压包含用evosuite生成的测试样例的压缩包
2. 在解压后的文件夹中，找到测试样例的位置，并用大模型生成的test case代替evosuite生成的测试样例
3. 采用压缩命令，将新的文件夹压缩，并用defects4j命令计算coverage rate
"""

def get_context(java_file):
    contexts = []
    with open(java_file) as f:
        for line in f:
            line = line.strip()
            contexts += [line]
            if line.startswith('@Test'):
                break
    return contexts

def read_json(file_dir):
    with open(file_dir) as f:
        data = json.load(f)
    return data


# 利用LLM生成的test_case文件，将其转为字典形式存储
cot_generated_test_dir = '/data1/junweizhang/test_generation/predicted_result/codellama_combine_7b_rl_cot_processed_merge_tb.csv'
generated_df = pd.read_csv(cot_generated_test_dir)

# 创建一个嵌套字典来保存数据
nested_dict = {}
for index, row in generated_df.iterrows():
    project = row['project_id']
    bug = row['bug_id']
    target = row['final_target']
    #target = target.split('Test case:')[1]
    if project not in nested_dict:
        nested_dict[project] = {}
    if bug not in nested_dict[project]:
        nested_dict[project][bug] = []
    nested_dict[project][bug].append(target)

all_num_bug = 0
num_pass = 0
num_bug_detection = 0
buggy_fail = True
fixed_fail = True
num_fp = 0
num_tn = 0
num_tp = 0
num_fn = 0
all_num_fail = 0

for project in nested_dict.keys():
    bug_list = nested_dict[project].keys()
    print(project, flush=True)
    for bug in bug_list:
        print(bug, flush=True)
        #all_num_bug += 1
        bud_id = int(bug)

        generate_test_list = nested_dict[project][bug]
        for generate_test_case in generate_test_list:
            all_num_bug += 1
            print(all_num_bug, flush=True) 
            test_tar_dir = f'{all_projects_dir}/{project}/{generator}/{bug}/{project}-{bug}b-{generator}.{bug}.tar.bz2'
            tar = tarfile.open(test_tar_dir, "r:bz2")
            output = f'{aggregate_dir}/{project}/{generator}/{bug}/'
            if not os.path.exists(output):
                os.makedirs(output)
            tar.extractall(output)
            tar.close()
        
            os.chdir(output)
            test_file = str(list(Path('.').rglob('*ESTest.java'))[0])
            fold_name = test_file.split("/")[0]
            ori_test_dir = f'{aggregate_dir}/{project}/{generator}/{bug}/{test_file}'
            with open(ori_test_dir) as f:
                content = f.read()
            contents = content.split("\n")
            content_lines = []
            for i in contents:
                if '@Test(timeout = 4000)' in i:
                    break
                else:
                    i = str(i)
                    content_lines.append(i)
            tmp_content = content_lines
            generate_test_case = str(generate_test_case)
            tmp_content.append(generate_test_case)
            tmp_content.append('}')
            final_test = '\n'.join(tmp_content)   # the test case generated from the LLM
        
            output_file = f"{aggregate_dir}/{project}/{generator}/{bug}/{fold_name}"
            compressed_filename = f'{aggregate_dir}/{project}/{generator}/{bug}/{project}-{bug}b-{generator}.{bug}.tar.bz2'
            with open(ori_test_dir, "w") as java_file:
                java_file.write(final_test)
            with tarfile.open(compressed_filename, "w:bz2") as tar:
                tar.add(output_file, arcname=os.path.basename(output_file))
        
            result_output = f"/data1/junweizhang/test_generation/bug_detection/{project}/{bug}"
            if os.path.exists(result_output):
                shutil.rmtree(result_output)
            #if not os.path.exists(result_output):
            #    os.makedirs(result_output)
        
            cmd = f'/data1/junweizhang/defects4j/framework/bin/run_bug_detection.pl -p {project} -d {aggregate_dir}/{project}/{generator}/{bug} -o {result_output} -v {bug}b -t /data1/junweizhang/evo_tmp'
            #logging.info(f'running ({i}/{tot}):', cmd)
            res = subprocess.run(cmd.split(), capture_output=True, timeout=60)
            stdout = res.stdout.decode('utf-8')
            stderr = res.stderr.decode('utf-8')
            if 'FAIL' in stdout or 'FAIL' in stderr:
                buggy_fail=True
                #logging.error(f'failed: {cmd}')
                #logging.error(stdout)
                #logging.error(stderr)
            else:
                buggy_fail = False
                num_pass += 1

            #num_ok = stderr.count('.OK')
            num_fail = stderr.count('FAIL')

            pattern = '/data1/junweizhang/evo_tmp/run_bug_detection.pl_*'
            #res = subprocess.run(cmd.split(), capture_output=True, timeout=60)
            item = glob.glob(pattern)
            for item in glob.glob(pattern):
                if os.path.isdir(item):
                    shutil.rmtree(item)  # 删除包含内容的文件夹
            
            if num_fail>0:
                all_num_fail += 1
                #ratio_line = 0.0
                #ratio_branch = 0.0
            else:
                coverage_dir = f'{result_output}/bug_dection'
                if not os.path.exists(coverage_dir):
                    continue
                with open(coverage_dir) as f:
                    content = f.read()
                contents = content.split("\n")
                metrics = contents[1].split(",")
                print("metrics:", metrics, flush=True)
                if len(metrics)>1 and ('-' not in contents[1]):
                    num_pass += 1
                    project_id = metrics[0]
                    version_id = metrics[1]
                    test_suite_source = metrics[2]
                    test_id = metrics[3]
                    test_classification = metrics[4]
                    num_trigger = metrics[5]
                    num_bug_detection += num_trigger

            test_tar_dir = f'{fixed_project_dir}/{project}/{generator}/{bug}/{project}-{bug}f-{generator}.{bug}.tar.bz2'
            tar = tarfile.open(test_tar_dir, "r:bz2")
            output = f'{fixed_aggregate_dir}/{project}/{generator}/{bug}/'
            if not os.path.exists(output):
                os.makedirs(output)
            tar.extractall(output)
            tar.close()
            os.chdir(output)
            test_file = str(list(Path('.').rglob('*ESTest.java'))[0])
            fold_name = test_file.split("/")[0]
            ori_test_dir = f'{fixed_aggregate_dir}/{project}/{generator}/{bug}/{test_file}'
            with open(ori_test_dir) as f:
                content = f.read()
            contents = content.split("\n")
            content_lines = []
            for i in contents:
                if '@Test(timeout = 4000)' in i:
                    break
                else:
                    i = str(i)
                    content_lines.append(i)
            tmp_content = content_lines
            generate_test_case = str(generate_test_case)
            tmp_content.append(generate_test_case)
            tmp_content.append('}')
            final_test = '\n'.join(tmp_content)   # the test case generated from the LLM
            output_file = f"{fixed_aggregate_dir}/{project}/{generator}/{bug}/{fold_name}"
            compressed_filename = f'{fixed_aggregate_dir}/{project}/{generator}/{bug}/{project}-{bug}f-{generator}.{bug}.tar.bz2'
            with open(ori_test_dir, "w") as java_file:
                java_file.write(final_test)
            with tarfile.open(compressed_filename, "w:bz2") as tar:
                tar.add(output_file, arcname=os.path.basename(output_file))
            result_output = f"/data1/junweizhang/test_generation/bug_detection/{project}/{bug}"
            if os.path.exists(result_output):
                shutil.rmtree(result_output)
            #cmd = f'/data1/junweizhang/defects4j/framework/bin/run_bug_detection.pl -p {project} -d {fixed_aggregate_dir}/{project}/{generator}/{bug} -o {result_output} -v {bug}f -t /data1/junweizhang/evo_tmp'
            cmd = f'/data1/junweizhang/defects4j/framework/bin/run_bug_detection.pl -p {project} -d {aggregate_dir}/{project}/{generator}/{bug} -o {result_output} -v {bug}b -t /data1/junweizhang/evo_tmp'
            #logging.info(f'running ({i}/{tot}):', cmd)
            res = subprocess.run(cmd.split(), capture_output=True, timeout=60)
            stdout = res.stdout.decode('utf-8')
            stderr = res.stderr.decode('utf-8')
            if 'FAIL' in stdout or 'FAIL' in stderr:
                fixed_fail = True
                #logging.error(f'failed: {cmd}')
                #logging.error(stdout)
                #logging.error(stderr)
            else:
                print("fixed sucess...")
                fixed_fail = False
            #pattern = '/data1/junweizhang/evo_tmp/run_bug_detection.pl_*'
            pattern = '/data1/junweizhang/evo_tmp/run_bug_detection.pl_*'
            item = glob.glob(pattern)
            for item in glob.glob(pattern):
                if os.path.isdir(item):
                    shutil.rmtree(item)  # 删除包含内容的文件夹
            
            if buggy_fail and fixed_fail:
                num_fp += 1
            elif buggy_fail and not fixed_fail:
                num_tp += 1
            elif not buggy_fail and fixed_fail:
                num_fn += 1
            elif not buggy_fail and not fixed_fail:
                num_tn += 1

fpr = num_fp/(num_fp+num_fn)
avg_fail_ratio = all_num_fail/all_num_bug
avg_number_bug = num_bug_detection/num_pass
print('all_num_focals: ', all_num_bug, 'all_num_pass: ', num_pass, 'num_bug_detection:', num_bug_detection, 'avg_number_bug: ', avg_number_bug, 'fpr:', fpr, 'num_fp:', num_fp, 'num_tp:', num_tp, 'num_fn:', num_fn, 'num_tn:', num_tn, flush=True)
