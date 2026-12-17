import time
import json
import openai
import os
import ast
import pandas as pd
import argparse

openai.organization = ""    # organization_key
openai.api_key = ''         # api_key
os.environ['OPENAI_API_KEY']=""    # OPENAI_API_KEY

color_prefix_by_role = {
    "system": "\033[0m",  # gray
    "user": "\033[0m",  # gray
    "assistant": "\033[92m",  # green
}


def print_messages(messages, color_prefix_by_role=color_prefix_by_role) -> None:
    """Prints messages sent to or from GPT."""
    for message in messages:
        role = message["role"]
        color_prefix = color_prefix_by_role[role]
        content = message["content"]
        print(f"{color_prefix}\n[{role}]\n{content}")


def print_message_delta(delta, color_prefix_by_role=color_prefix_by_role) -> None:
    """Prints a chunk of messages streamed back from GPT."""
    if "role" in delta:
        role = delta["role"]
        color_prefix = color_prefix_by_role[role]
        print(f"{color_prefix}\n[{role}]\n", end="")
    elif "content" in delta:
        content = delta["content"]
        print(content, end="")
    else:
        pass


# example of a function that uses a multi-step prompt to write unit tests
def unit_tests_from_function(
    function_to_test: str,  # java function to test, as a string
    unit_test_package: str = "Junit",  # unit testing package; use the name as it appears in the import statement
    approx_min_cases_to_cover: int = 7,  # minimum number of test case categories to cover (approximate)
    print_text: bool = False,  # optionally prints text; helpful for understanding the function & debugging
    explain_model: str = "gpt-3.5-turbo",  # model used to generate text plans in step 1
    plan_model: str = "gpt-3.5-turbo",  # model used to generate text plans in steps 2 and 2b
    execute_model: str = "gpt-3.5-turbo",  # model used to generate code in step 3
    temperature: float = 0.4,  # temperature = 0 can sometimes get stuck in repetitive loops, so we use 0.4
    reruns_if_fail: int = 1,  # if the output code cannot be parsed, this will re-run the function up to N times
):
    """Returns a unit test for a given Java function, using a 3-step GPT prompt."""

    # create a markdown-formatted prompt that asks GPT to complete a unit test
    package_comment = ""
    if unit_test_package == "junit":
        package_comment = "// below, each test case is represented by a tuple passed to the @Test public void"
    execute_system_message = {
        "role": "system",
        "content": "You are a world-class JAVA developer with an eagle eye for unintended bugs and edge cases. You write careful, accurate unit tests. When asked to reply only with code, you write all of your code in a single block.",
    }
    execute_user_message = {
        "role": "user",
        "content": f"""Using JAVA and the `{unit_test_package}` package, write a suite of unit tests for the function, following the cases above. Include helpful comments to explain each line. Reply only with code, formatted as follows:

```java
// function to test
{function_to_test}

// unit tests
{package_comment}
{{insert unit test code here}}
```""",
    }
    execute_messages = [
        execute_system_message,
    ]
    execute_messages += [execute_user_message]
    if print_text:
        print_messages([execute_system_message, execute_user_message])

    execute_response = openai.ChatCompletion.create(
        model=execute_model,
        messages=execute_messages,
        temperature=temperature,
        stream=True,
    )
    execution = ""
    for chunk in execute_response:
        delta = chunk["choices"][0]["delta"]
        if print_text:
            print_message_delta(delta)
        if "content" in delta:
            execution += delta["content"]
    # check the output for errors
    code = execution.split("```java")[1].split("```")[0].strip()
    return code


def main():
    idx = 1
    examples = []
    df = pd.read_csv("../dataset/all_tests_d4j.csv")
    data = df.to_dict("records")
    data = data[546:]
    for js in data:
        try:
            src_fm = js['src_fm']
            code = unit_tests_from_function(src_fm, approx_min_cases_to_cover=5, print_text=False)
            js['gpt_test'] = code
            examples.append(js)
            idx += 1
            # time.sleep(60)  # 暂停1分钟
            if idx%10==0:
                print(idx, flush=True)
        except Exception as e:
            print("Exception:", e, idx, flush=True)
            time.sleep(60)  # 暂停1分钟
            continue
    b = json.dumps(examples)
    f = open("../dataset/all_tests_gpt_no_cot.json", 'w')
    f.write(b)
    f.close()
    print("finish")


if __name__ == "__main__":
    main()



