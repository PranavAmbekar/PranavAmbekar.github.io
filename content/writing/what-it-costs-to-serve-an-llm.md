# What It Really Costs to Serve an LLM: Memory, Speed and Money

*By Pranav Ambekar*

---

![Llama 3.1 70B for 32 users: monthly GPU bill by provider](cost-by-provider.png)

## The short version

- **Llama 3.1 70B fits on two H100s and serves zero users on them.** The weights
  take 141 GB; after the serving engine's memory cap there's nothing left for
  conversations. Four cards serve up to 51 users at 8K tokens each.
- **The same H100 costs between $4.59 and $12.29 an hour,** depending on where
  you rent it. Serving 32 users comes to $13,403 a month at the cheapest listed
  price and $35,887 at the most expensive.
- **Speed is set by memory bandwidth, not compute.** Every generated token reads
  all 141 GB of weights. One user gets about 56 tokens per second on four
  H100s; 32 users get about 35 each, and total output rises twentyfold.
- **A hosted API is usually far cheaper per token.** Rented H100s produce Llama
  70B output at $2.25 per million tokens when they're 100% busy, against $0.32
  from a listed API. At a realistic 30% load, it's 23 times more expensive.

Every number here comes from [llm-gpu-memory](https://github.com/PranavAmbekar/cloud-native/tree/main/projects/llm-gpu-memory),
a small open-source tool I wrote. You can rerun all of them with one command.

## Why "how many GPUs?" is the wrong first question

Ask how many GPUs a model needs and most answers divide the weights by the
card size. Llama 3.1 70B has 70.6 billion parameters at 2 bytes each in bf16:
141 GB. An H100 has 80 GB. Two cards, done.

Except the model doesn't run on its own. Each conversation keeps a **KV
cache**: the attention keys and values for every token so far, so the model
doesn't recompute them on every step. For Llama 3.1 70B that is:

```text
2 (keys and values) x 80 layers x 8 KV heads x 128 dims x 2 bytes = 327,680 bytes per token
x 8,192 tokens = 2.68 GB per conversation
```

The serving engine also doesn't use all of the card. vLLM claims 90% of GPU
memory by default (`gpu_memory_utilization`), and some of that goes to
activations and CUDA graphs. On two H100s:

```text
usable    = 2 x 80 GB x 0.90          = 144.0 GB
weights                                = 141.1 GB
reserve   = 2 x 2 GB                   =   4.0 GB
KV budget = 144.0 - 141.1 - 4.0        =  -1.1 GB  -> zero users
```

The right question is: **how many users, with how much context each, on which
GPU?** That's what the tool answers:

```text
$ llm-gpu-memory meta-llama/Llama-3.1-70B-Instruct --users 32 --provider aws
meta-llama/Llama-3.1-70B-Instruct: 70.6B params, 80 layers, 8 KV heads x 128
weights bf16: 141.1 GB   KV cache bf16: 2.68 GB per 8,192-token conversation
price: aws p5.48xlarge us-east-1, $6.88/GPU-hour on demand (checked 2026-12-20)

GPUs             KV budget max users priced at tok/s/user   $/hour  $/user/mo  $/1M tok
1 x H100-80GB        -71.1         0         -          -        -          -         -
2 x H100-80GB         -1.1         0         -          -        -          -         -
4 x H100-80GB        138.9        51        32         35   $27.52       $628     $6.74  <-
8 x H100-80GB        418.9       156       156         29   $55.04       $258     $3.41

speed and cost are for the 'priced at' users, each at 8,192 tokens; $/1M tok assumes 100% load

32 users x 8,192 tokens: 4 x H100-80GB
```

Tensor parallelism splits the model across 1, 2, 4 or 8 GPUs, so three cards
isn't an option for this model; four is the smallest setup that works.

## Speed: why every token reads the whole model

Generating text happens one token at a time, and each step multiplies the
current state by every weight in the model. For a single user, that means
reading all 141 GB from GPU memory to produce one token. Compute isn't the
limit; memory bandwidth is.

An H100 reads memory at 3.35 TB/s (NVIDIA's spec sheet). Four of them, at a
conservative 60% of peak:

```text
bytes per step = 141.1 GB weights + 2.7 GB of KV cache = 143.8 GB
step time      = 143.8 GB / (4 x 3.35 TB/s x 0.6)       = 17.9 ms
speed          = 1 / 17.9 ms                             = about 56 tokens/s
```

Now add users. They share the same pass over the weights, and each adds only
its own KV cache to the bytes read:

| Users on 4 x H100 | Tokens/s per user | Tokens/s total |
|---:|---:|---:|
| 1 | 56 | 56 |
| 8 | 50 | 396 |
| 32 | 35 | 1,133 |

That's why serving engines batch requests: per-user speed drops slowly while
total output climbs fast. It's also why cheap cards struggle. An L4 reads
memory at 300 GB/s, so even an 8B model generates about 11 tokens per second
on one card, against about 117 on an H100.

## Money: same GPU, very different bills

On-demand list prices per GPU-hour, checked on 20 December 2026:

```text
GPU        provider instance           region        $/GPU-hour
A100-40GB  aws      p4d.24xlarge       us-east-1           2.74
A100-80GB  lambda   HGX A100           us                  3.19
A100-80GB  azure    ND96amsr_A100_v4   eastus              4.10
H100-80GB  lambda   HGX H100           us                  4.59
H100-80GB  aws      p5.48xlarge        us-east-1           6.88
H100-80GB  gcp      a3-highgpu-8g      us-central1        11.06
H100-80GB  azure    ND96isr_H100_v5    eastus             12.29
H200       aws      p5e.48xlarge       us-east-1           7.91
L4         aws      g6.xlarge          us-east-1           0.81
L4         gcp      g2-standard-8      us-central1         0.85
L40S       aws      g6e.xlarge         us-east-1           1.86
```

AWS prices are from instances.vantage.sh, because AWS's own instance pages
don't list them. Azure's come from its public Retail Prices API, Google
Cloud's from its pricing page, and Lambda's from lambda.com.

For Llama 3.1 70B serving 32 users on four H100s:

| Provider | $/GPU-hour | $/month | $/user/month |
|---|---:|---:|---:|
| Lambda | 4.59 | 13,403 | 419 |
| AWS | 6.88 | 20,090 | 628 |
| Google Cloud | 11.06 | 32,299 | 1,009 |
| Azure | 12.29 | 35,887 | 1,121 |

That's a 2.7x spread for the same chip. These are list prices; reserved,
committed-use and spot prices are much lower, and the big clouds bundle
networking, security and compliance that a GPU cloud may not. Pass your real
rate with `--price`.

## Self-host or pay per token?

Hosted APIs sell open models by the token. DeepInfra lists Llama 3.3 70B
(Turbo) at $0.32 per million output tokens. Same model, self-hosted in fp8 on
the cheapest listed H100s:

```text
$ llm-gpu-memory meta-llama/Llama-3.3-70B-Instruct --weights fp8 --kv fp8 \
    --users 32 --provider lambda --api-price 0.32
...
self-hosted $2.25 vs API $0.32 per 1M output tokens: 7.0x more expensive
```

And that's with the GPUs busy every second of every day. Real traffic has
nights and weekends. At 30% average load (`--load 0.3`) it's $7.50 per
million: 23 times the API.

An API provider runs thousands of customers on the same GPUs, keeps them busy
around the clock and buys hardware at volume. One company renting GPUs by the
hour can't match that on price.

So why self-host at all? For reasons that aren't on the invoice:

- **Data that can't leave** your network or your country.
- **Your own fine-tuned model**, which no API hosts.
- **Predictable latency** that doesn't depend on someone else's traffic.
- **Hardware you already own**, which changes the price per hour completely.

If none of those apply, start with an API and let the tool tell you when your
traffic makes owning the hardware worth it.

## What these numbers leave out

- **Generation only.** Prompt processing (prefill), compute limits and network
  between GPUs are ignored, so speed is an upper bound.
- **Worst-case context.** Every user is assumed to be at full context, which
  makes the per-token cost pessimistic for short chats.
- **A guessed efficiency.** 60% of peak bandwidth is a conservative assumption,
  not a measurement.
- **GPUs only.** Storage, egress, idle replicas and engineers aren't counted,
  and input tokens aren't priced separately.
- **Prices move.** The tool's CI fails once its price list is 120 days old, so
  it never quotes stale numbers quietly.

## Try it

```bash
pip install "git+https://github.com/PranavAmbekar/cloud-native#subdirectory=projects/llm-gpu-memory"
llm-gpu-memory --prices
llm-gpu-memory Qwen/Qwen2.5-7B-Instruct --gpu L4 --users 16
```

It reads any model's configuration from Hugging Face, so new models work on
the day they're released. If it gets your model wrong, open an issue or tell me
on [LinkedIn](https://www.linkedin.com/in/pranav-a-a029921b1/).
