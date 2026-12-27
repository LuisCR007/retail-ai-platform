# Maquina que imita al runner de GitHub: imagen de la comunidad de act mas lo que los pipelines dan por instalado.
FROM catthehacker/ubuntu:act-24.04
RUN apt-get update -q && apt-get install -y -q --no-install-recommends python3-venv python3-pip python3-yaml jq unzip libgl1 libglib2.0-0 \
 && printf '[global]\nbreak-system-packages = true\n' > /etc/pip.conf \
 && curl -fsSLo /tmp/act.tgz https://github.com/nektos/act/releases/download/v0.2.98/act_Linux_x86_64.tar.gz \
 && echo "d3344bd0810c04b000d2444030b08c90ab9fbf905bbe2c3e26298be00c620d65  /tmp/act.tgz" | sha256sum -c - \
 && tar xzf /tmp/act.tgz -C /usr/local/bin act \
 && curl -fsSLo /tmp/maven.tgz https://archive.apache.org/dist/maven/maven-3/3.9.11/binaries/apache-maven-3.9.11-bin.tar.gz \
 && echo "bcfe4fe305c962ace56ac7b5fc7a08b87d5abd8b7e89027ab251069faebee516b0ded8961445d6d91ec1985dfe30f8153268843c89aa392733d1a3ec956c9978  /tmp/maven.tgz" | sha512sum -c - \
 && tar xzf /tmp/maven.tgz -C /opt && ln -s /opt/apache-maven-3.9.11/bin/mvn /usr/local/bin/mvn \
 && curl -fsSLo /tmp/trivy.tgz https://github.com/aquasecurity/trivy/releases/download/v0.70.0/trivy_0.70.0_Linux-64bit.tar.gz \
 && echo "8b4376d5d6befe5c24d503f10ff136d9e0c49f9127a4279fd110b727929a5aa9  /tmp/trivy.tgz" | sha256sum -c - \
 && tar xzf /tmp/trivy.tgz -C /usr/local/bin trivy && rm /tmp/*.tgz \
 && curl -fsSLo /usr/local/bin/kubectl https://dl.k8s.io/release/v1.34.2/bin/linux/amd64/kubectl \
 && echo "$(curl -fsSL https://dl.k8s.io/release/v1.34.2/bin/linux/amd64/kubectl.sha256)  /usr/local/bin/kubectl" | sha256sum -c - \
 && chmod +x /usr/local/bin/kubectl && git config --system --add safe.directory '*'
