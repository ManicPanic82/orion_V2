def parse_line(line):
    key, value = line.split('=')
    return key.strip(), int(value)


def parse_all(lines):
    return dict(parse_line(line) for line in lines)
