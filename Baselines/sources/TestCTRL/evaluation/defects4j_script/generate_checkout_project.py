import os
from collections import defaultdict
from tqdm import tqdm
from pathlib import Path
import glob
import logging
import os, re, csv, argparse
import pandas as pd
import subprocess as sp
from joblib import delayed, Parallel

TMP_DIR = "/data1/junweizhang/tmp/extract_tests"
errs = defaultdict(int)
# "Chart":[1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26]
D4J_BUG_IDS = {"Cli":[1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,
                      29,30,31,32,33,34,35,36,37,38,39,40],
               "Csv":[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16],
               "Gson":[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18],
               "Lang":[1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20,
                       21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38,
                       39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56,
                       57, 58, 59, 60, 61, 62, 63, 64, 65]}


# run the cmd of checkout -p 
def checkout_project(project, bug_num):
    outpath = os.path.join(TMP_DIR, "{}_{}_buggy/".format(project, bug_num))
    if os.path.isdir(outpath): 
        return outpath

    print("checking out {} {} into {}".format(project, bug_num, outpath), flush=True)
    sp.call(["/data1/junweizhang/defects4j/framework/bin/defects4j", "checkout", "-p", project, "-v", bug_num + "b", "-w", outpath])

    return outpath


# return the string that has project id and bug num
def get_bug_id(project, bug_num):
    return f"{project}{bug_num}"


def main(njobs):
    input_data = []
    metadata = []
    if not os.path.exists(TMP_DIR):
        os.makedirs(TMP_DIR)
    print("Checking out repos", flush=True)
    bug_repos = {}
    task_args = []
    for project_id in D4J_BUG_IDS.keys():
        bug_ids = D4J_BUG_IDS[project_id]
        for bid in bug_ids:
            print(project_id, bid, flush=True)
            task_args.append((project_id, str(bid)))

    tasks = [delayed(checkout_project)(*task_arg) for task_arg in task_args]
    out_paths = Parallel(n_jobs=njobs, prefer='processes')(tqdm(tasks))
    for (project, bug_num), out_path in zip(task_args, out_paths):
        bug_repos[get_bug_id(project, bug_num)] = out_path
    return bug_repos


if __name__ == "__main__":
    njobs = 5
    bug_repos = main(njobs)
    print(bug_repos, flush=True)
